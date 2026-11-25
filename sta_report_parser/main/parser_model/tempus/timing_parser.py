"""Parse the full-clock SOCV report format, retaining source row coordinates."""
import math
import logging
from contextvars import ContextVar
import re
from decimal import Decimal

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
LOCATION = rf"\(\s*{NUMBER}\s*,\s*{NUMBER}\s*\)"
OLD_ROW = re.compile(
    r"^\s*(?P<instance>\S+)\s+(?P<cell>\S+)\s+(?P<arc>.+?)\s+"
    + r"\s+".join(r"(?P<%s>\S+)" % key for key in
                    ("fanout", "cap", "trans", "delta", "sensit", "mean", "path", "derate", "voltage"))
    + rf"\s+(?P<location>{LOCATION})\s*$"
)
NEW_ROW = re.compile(
    r"^\s*(?P<instance>\S+)\s+(?P<cell>\S+)\s+(?P<arc>.+?)\s+(?P<net>\S+)\s+"
    + r"\s+".join(r"(?P<%s>\S+)" % key for key in
                    ("fanout", "cap", "trans", "delta", "sensit", "mean", "path", "derate", "annotation_symbol", "voltage"))
    + rf"\s+(?P<location>{LOCATION})\s*(?P<flags>.*?)\s*$"
)
NEW_ROW_NO_LOCATION = re.compile(
    r"^\s*(?P<instance>\S+)\s+(?P<cell>\S+)\s+(?P<arc>.+?)\s+(?P<net>\S+)\s+"
    + r"\s+".join(r"(?P<%s>\S+)" % key for key in
                    ("fanout", "cap", "trans", "delta", "sensit", "mean", "path", "derate", "annotation_symbol", "voltage"))
    + r"\s+(?P<location>-)\s+"
    + r"(?P<flags>(?:\([^)]*\)|C1C(?:2|N)|-)(?:\s+(?:\([^)]*\)|C1C(?:2|N)))*)\s*$"
)
ARC = re.compile(r"^(\S+)\s+([\^v])\s*->\s*(\S+)\s+([\^v])$")
BOUNDARY_ARC = re.compile(r"^(\S+)\s+([\^v])$")
REPORT_SOURCE = ContextVar("tempus_report_source", default="<in-memory>")
REPORT_VIEW = ContextVar("tempus_report_view", default="<not reported>")


def row_diagnostic(lines, info, index, reason, warning=False):
    view = next((line.split(':', 1)[1].strip() for line in lines
                 if line.startswith('Analysis View:')), REPORT_VIEW.get())
    message = (f"Tempus: report={REPORT_SOURCE.get()} view={view} Path={info['number']} "
               f"line={index + 1} {reason}; original={lines[index]!r}")
    if warning:
        logging.warning(message)
    else:
        logging.error(message)
    return message


def is_explanatory_row(line, columns):
    """Skip explicit annotations only; ambiguous text remains a parsing error."""
    if not line.strip():
        return True
    if not re.match(r"^\s*(?:#|//|\*\s|(?:Note|Warning|Info|Information|Remark|Comment)\s*:)",
                    line, re.IGNORECASE):
        return False
    # A timing-looking row must never disappear merely because its instance
    # happens to begin with an annotation word.
    cells = {key: line[start:end].strip() for key, start, end in columns if key}
    return not (re.fullmatch(NUMBER, cells.get('path', ''))
                or ARC.fullmatch(cells.get('arc', ''))
                or BOUNDARY_ARC.fullmatch(cells.get('arc', '')))

LEGACY_HEADERS = {
    "Instance Cell Arc Fanout Load Retime Incr Retime Retime Arrival Total Derate Voltage Pin": "old",
    "Instance Cell Arc Net Fanout Load Retime Incr Retime Retime Arrival Total Derate Arc Voltage Pin Flags": "new",
}
HEADER_FIELDS = {
    "Instance": "instance", "Cell": "cell", "Arc": "arc", "Net": "net",
    "Fanout": "fanout", "Load": "cap", "Retime Slew Mean": "trans",
    "Incr Delay": "delta", "Retime Delay Sigma": "sensit",
    "Retime Delay Mean": "mean", "Arrival Time": "path",
    "Total Derate": "derate", "Arc Annotation": "annotation_symbol",
    "Voltage": "voltage", "Pin Location": "location", "Flags": "flags",
}


def timing_columns(header_lines):
    """Resolve multi-line column names, including boundaries of unknown columns."""
    first = header_lines[0]
    starts = [m.start() for m in re.finditer(r"\S.*?(?=\s{2,}|$)", first)]
    columns = []
    seen = set()
    for j, start in enumerate(starts):
        end = starts[j + 1] if j + 1 < len(starts) else None
        name = " ".join(part for line in header_lines
                        if (part := line[start:end].strip()))
        name = " ".join(name.split())
        field = HEADER_FIELDS.get(name)
        if field:
            if field in seen:
                raise ValueError(f"Tempus: duplicate timing column {name}")
            seen.add(field)
        else:
            logging.warning("Tempus: ignoring timing column %r", name)
        columns.append((field, start, end))
    required = set(HEADER_FIELDS.values()) - {"net", "annotation_symbol", "flags"}
    missing = required - seen
    if missing:
        raise ValueError(f"Tempus: missing timing columns: {', '.join(sorted(missing))}")
    return columns


def timing_row_by_columns(line, columns, line_idx):
    row = {"spans": {}}
    for field, start, end in columns:
        if field is None:
            continue
        piece = line[start:end]
        value = piece.strip()
        if not value and field not in ("net", "annotation_symbol", "flags"):
            raise ValueError(f"Tempus: missing {field} at line {line_idx + 1}")
        row[field] = value
        offset = start + len(piece) - len(piece.lstrip())
        row["spans"][field] = (offset, offset + len(value))
    return row


def number(value, field):
    if not re.fullmatch(NUMBER, str(value)) or not math.isfinite(float(value)):
        raise ValueError(f"Tempus {field}: missing or invalid number {value!r}")
    return float(value)


def validate_timing_row(row, index):
    number(row['path'], f'Arrival Time line {index + 1}')
    for key in ('fanout', 'cap', 'trans', 'delta', 'sensit', 'mean', 'voltage'):
        if row[key] != '-':
            number(row[key], f'{key} line {index + 1}')
    if row['location'] != '-' and not re.fullmatch(LOCATION, row['location']):
        raise ValueError('missing or invalid location')


def difference(current, previous):
    number(current, "Arrival Time")
    number(previous, "previous Arrival Time")
    return str(Decimal(current) - Decimal(previous))


def parse_timing(text, mode=None):
    lines = text.splitlines()
    title = re.match(
        r"Path\s+(\d+):\s+(VIOLATED|MET)\s+.*?\b(Setup|Recovery|Hold|Removal)\s+Check with Pin\s+(\S+)",
        lines[0],
    )
    output_assertion = re.match(
        r"Path\s+(\d+):\s+(VIOLATED|MET)\s+(Early|Late) External Delay Assertion\s*$",
        lines[0],
    )
    if not title and not output_assertion:
        raise ValueError("Tempus: unsupported or missing Path header")
    if output_assertion:
        title = output_assertion
        check_type = output_assertion[3].lower() + "_external"
    else:
        check_type = title[3].lower()
    inferred_mode = "setup" if check_type in ("setup", "recovery", "late_external") else "hold"
    normalized_mode = str(mode or inferred_mode).strip().lower()
    if normalized_mode not in ("setup", "hold"):
        raise ValueError(f"Tempus: unsupported STA mode {normalized_mode!r}")
    if normalized_mode != inferred_mode:
        raise ValueError(
            f"Tempus: report check type {check_type!r} does not match mode {normalized_mode!r}"
        )
    info = {
        "number": int(title[1]),
        "status": title[2],
        "check_type": check_type,
        "mode": normalized_mode,
        "reference_pin": title[4] if check_type not in ("early_external", "late_external") else "",
    }
    for label, key in (("Beginpoint", "start"), ("Endpoint", "end")):
        match = next((re.match(rf"{label}:\s+(\S+)\s+\(([\^v])\).*?'([^']+)'", line)
                      for line in lines if line.startswith(label + ":")), None)
        if not match:
            raise ValueError(f"Tempus: missing {label} pin/clock")
        info[key], info[key + "_edge"], info[key + "_clock"] = match.groups()
    group = next((re.match(r"Path Groups:\s*\{(.+)\}", line) for line in lines
                  if line.startswith("Path Groups:")), None)
    if not group:
        raise ValueError("Tempus: missing Path Groups")
    info["group"] = group[1]
    summary_patterns = (
        (r"(?:=\s*)?Slack Time", "slack", "Slack Time"),
        (r"=\s*Required Time", "required", "Required Time"),
        (r"(?:-\s*)?Arrival Time", "arrival", "Arrival Time"),
        (r"\+\s*Phase Shift", "period", "Phase Shift"),
    )
    for pattern, key, label in summary_patterns:
        found = [(i, re.match(rf"\s*{pattern}\s+({NUMBER})(?:\s|$)", line))
                 for i, line in enumerate(lines)]
        found = [(i, m) for i, m in found if m]
        if len(found) != 1:
            raise ValueError(f"Tempus: expected one {label}")
        i, m = found[0]
        info[key] = number(m[1], label)
        info[key + "_line"] = i
    uncertainty_matches = [
        (i, re.match(rf"\s*[+-]\s*Uncertainty\s+({NUMBER})(?:\s|$)", line))
        for i, line in enumerate(lines)
    ]
    uncertainty_matches = [(i, match) for i, match in uncertainty_matches if match]
    if len(uncertainty_matches) > 1:
        raise ValueError("Tempus: expected at most one Uncertainty")
    if uncertainty_matches:
        uncertainty_line, uncertainty_match = uncertainty_matches[0]
        info["uncertainty"] = number(uncertainty_match[1], "Uncertainty")
        info["uncertainty_line"] = uncertainty_line
    else:
        info["uncertainty"] = 0.0
        info["uncertainty_line"] = None
    info["library_setup"] = None
    info["library_setup_line"] = None
    info["library_setup_span"] = None
    info["library_hold"] = None
    info["library_hold_line"] = None
    info["library_hold_span"] = None
    if check_type in ("setup", "recovery"):
        setup_label = "Setup" if check_type == "setup" else "Recovery"
        setup_pattern = r"(?:Clock Gating\s+)?Setup" if check_type == "setup" else "Recovery"
        setup_matches = [
            (i, re.match(rf"\s*-\s*{setup_pattern}\s+({NUMBER})(?:\s|$)", line))
            for i, line in enumerate(lines)
        ]
        setup_matches = [(i, match) for i, match in setup_matches if match]
        if len(setup_matches) != 1:
            raise ValueError(f"Tempus: expected one {setup_label} value")
        setup_line, setup_match = setup_matches[0]
        info["library_setup"] = number(setup_match[1], f"Library {setup_label}")
        info["library_setup_line"] = setup_line
        info["library_setup_span"] = setup_match.span(1)
    if check_type in ("hold", "removal"):
        hold_label = "Hold" if check_type == "hold" else "Removal"
        hold_pattern = r"(?:Clock Gating\s+)?Hold" if check_type == "hold" else "Removal"
        hold_matches = [
            (i, re.match(rf"\s*\+\s*{hold_pattern}\s+({NUMBER})(?:\s|$)", line))
            for i, line in enumerate(lines)
        ]
        hold_matches = [(i, match) for i, match in hold_matches if match]
        if len(hold_matches) != 1:
            raise ValueError(f"Tempus: expected one {hold_label} value")
        hold_line, hold_match = hold_matches[0]
        info["library_hold"] = number(hold_match[1], f"Library {hold_label}")
        info["library_hold_line"] = hold_line
        info["library_hold_span"] = hold_match.span(1)
    boundaries = [i for i, line in enumerate(lines) if line.strip() in ("Timing Path:", "Other End Path:")]
    if check_type in ("early_external", "late_external"):
        headers = [i for i, line in enumerate(lines)
                   if re.search(r"\bInstance\b", line) and re.search(r"\bCell\b", line)]
        if len(headers) != 1:
            raise ValueError("Tempus: expected one output timing table")
        boundaries = [headers[0] - 1]
    elif len(boundaries) != 2:
        raise ValueError("Tempus: expected Timing Path and Other End Path tables")
    tables = []
    for table_index, begin in enumerate(boundaries):
        end = boundaries[table_index + 1] if table_index + 1 < len(boundaries) else len(lines)
        preamble_start = 0 if table_index == 0 else boundaries[0] + 1
        base_matches = [(i, re.match(rf"\s*= Beginpoint Arrival Time\s+({NUMBER})", lines[i]))
                        for i in range(preamble_start, begin)]
        base_matches = [(i, m) for i, m in base_matches if m]
        edge_matches = [(i, re.match(rf"\s*Clock (Rise|Fall) Edge\s+({NUMBER})", lines[i]))
                        for i in range(preamble_start, begin)]
        edge_matches = [(i, m) for i, m in edge_matches if m]
        if len(base_matches) != 1 or len(edge_matches) != 1:
            raise ValueError("Tempus: missing/ambiguous clock edge or Beginpoint Arrival Time")
        side = "launch" if table_index == 0 else "capture"
        info[side + "_base"] = base_matches[0][1][1]
        edge_line, edge = edge_matches[0]
        info[side + "_edge"] = edge[1]
        info[side + "_time"] = number(edge[2], "Clock Edge")
        info[side + "_line"] = edge_line
        rows = []
        in_table = False
        separator_count = 1 if check_type in ("early_external", "late_external") else 0
        header_seen = False
        row_format = ""
        header_lines = []
        columns = []
        for i in range(begin + 1, end):
            line = lines[i]
            if not in_table and re.search(r"\bInstance\b", line) and re.search(r"\bCell\b", line):
                normalized_header = " ".join(line.split())
                header_seen = True
                row_format = LEGACY_HEADERS.get(normalized_header, "columns")
                header_lines = [line]
                continue
            if line.strip() and set(line.strip()) == {"-"}:
                separator_count += 1
                if separator_count == 2:
                    if not header_seen:
                        raise ValueError("Tempus: missing timing column header")
                    # Existing reports use variable-width padding in their known
                    # layouts. Keep their anchored reader; extended/reordered
                    # layouts use the actual multi-line header coordinates.
                    columns = timing_columns(header_lines)
                    expected_order = list(HEADER_FIELDS.values())
                    if row_format == "old":
                        expected_order = [k for k in expected_order
                                          if k not in ("net", "annotation_symbol", "flags")]
                    if [field for field, _, _ in columns] != expected_order:
                        row_format = "columns"
                    in_table = True
                elif separator_count > 2:
                    break
                continue
            if not in_table:
                if header_seen:
                    header_lines.append(line)
                continue
            if is_explanatory_row(line, columns):
                row_diagnostic(lines, info, i, "extra explanation/blank row skipped", warning=True)
                continue
            try:
                if row_format == "columns":
                    row = timing_row_by_columns(line, columns, i)
                else:
                    match = (NEW_ROW if row_format == "new" else OLD_ROW).match(line)
                    if not match and row_format == "new":
                        match = NEW_ROW_NO_LOCATION.match(line)
                    if not match:
                        # Recover known fields by header position when extra
                        # text prevents the legacy full-line regex matching.
                        row = timing_row_by_columns(line, columns, i)
                    else:
                        row = match.groupdict()
                        row["spans"] = {key: match.span(key) for key in match.groupdict()}
                        try:
                            validate_timing_row(row, i)
                        except ValueError as legacy_error:
                            # A missing cell may make a whitespace regex shift
                            # its captures. Diagnose from the real column slots.
                            try:
                                row = timing_row_by_columns(line, columns, i)
                                validate_timing_row(row, i)
                            except ValueError as column_error:
                                raise ValueError(f"{legacy_error}; column check: {column_error}") from column_error
                validate_timing_row(row, i)
            except ValueError as exc:
                raise ValueError(row_diagnostic(lines, info, i, str(exc))) from exc
            row.setdefault("net", "")
            row.setdefault("annotation_symbol", "")
            row.setdefault("flags", "")
            row["line_idx"] = i
            row["incr"] = difference(row["path"], rows[-1]["path"] if rows else info[side + "_base"])
            rows.append(row)
        if not rows:
            raise ValueError(f"Tempus: empty {side} table")
        for j, row in enumerate(rows):
            arc = ARC.fullmatch(row["arc"])
            if arc:
                row["point"] = row["instance"] + "/" + arc[3]
                row["role"] = "output"
            elif row["instance"] == "-" and row["cell"] == "-":
                port = re.fullmatch(r"(\S+)\s+[\^v]", row["arc"])
                if not port:
                    raise ValueError(row_diagnostic(lines, info, row['line_idx'], f"unknown port arc {row['arc']}; missing pin mapping"))
                row["point"] = port[1]
                row["role"] = "port"
            elif (boundary_arc := BOUNDARY_ARC.fullmatch(row["arc"])):
                # A hierarchical block boundary is a pin timing point, not a
                # leaf-cell input-to-output arc.  Treat its increment as an
                # interconnect/boundary contribution so cell-delay statistics
                # never consume it.
                row["point"] = row["instance"] + "/" + boundary_arc[1]
                row["role"] = "input"
            elif row["arc"] == "-":
                next_arc = ARC.fullmatch(rows[j + 1]["arc"]) if j + 1 < len(rows) else None
                if next_arc and rows[j + 1]["instance"] == row["instance"]:
                    row["point"] = row["instance"] + "/" + next_arc[1]
                elif j == len(rows) - 1:
                    row["point"] = info["end"] if table_index == 0 else info["reference_pin"]
                    if check_type not in ("early_external", "late_external") and row["point"].rsplit("/", 1)[0] != row["instance"]:
                        raise ValueError(row_diagnostic(lines, info, row['line_idx'],
                                                        "endpoint instance does not match table; missing endpoint pin mapping"))
                else:
                    raise ValueError(row_diagnostic(lines, info, row['line_idx'], "cannot recover pin; missing pin mapping"))
                row["role"] = "port" if check_type in ("early_external", "late_external") and j == len(rows) - 1 else "input"
            else:
                raise ValueError(row_diagnostic(lines, info, row['line_idx'], f"unsupported arc {row['arc']}; missing pin/arc mapping"))
        tables.append(rows)
    launch = tables[0]
    capture = tables[1] if len(tables) == 2 else []
    starts = [i for i, row in enumerate(launch) if row["point"] == info["start"]]
    if len(starts) != 1:
        raise ValueError("Tempus: Beginpoint not uniquely found in Timing Path")
    start_index = starts[0]
    info["input_start"] = launch[start_index]["role"] == "port"
    info["output_end"] = launch[-1]["role"] == "port"
    boundary = start_index if info["input_start"] else start_index - 1
    start_arc = ARC.fullmatch(launch[start_index]["arc"])
    launch_reference_point = (
        launch[start_index]["instance"] + "/" + start_arc[1]
        if start_arc else None
    )
    # A hierarchical macro may report consecutive internal arcs before its
    # data output. The preceding row is then an output role, but can still be
    # the actual input point of the Beginpoint arc. Connectivity is the
    # invariant here, rather than the parser-assigned row role.
    if boundary < 0 or (not info["input_start"] and
                        launch[boundary]["point"] != launch_reference_point):
        raise ValueError("Tempus: missing launch reference pin before Beginpoint output")
    if launch[-1]["point"] != info["end"]:
        raise ValueError("Tempus: Timing Path does not end at Endpoint")
    info["launch_latency"] = 0.0 if info["input_start"] else float(difference(launch[boundary]["path"], info["launch_base"]))
    if info["output_end"]:
        other_end = [(i, re.match(rf"\s*Other End Arrival Time\s+({NUMBER})", line))
                     for i, line in enumerate(lines)]
        other_end = [(i, match) for i, match in other_end if match]
        if len(other_end) != 1:
            raise ValueError("Tempus: expected one Other End Arrival Time")
        info["capture_time"] = number(other_end[0][1][1], "Other End Arrival Time")
        info["capture_line"] = other_end[0][0]
        info["capture_edge"] = "Rise" if info["end_edge"] == "^" else "Fall"
        info["capture_latency"] = 0.0
    else:
        info["capture_latency"] = float(difference(capture[-1]["path"], info["capture_base"]))
    info["data_latency"] = float(difference(launch[-1]["path"], launch[start_index]["path"]))
    info["kind"] = ("in" if info["input_start"] else "reg") + "2" + ("out" if info["output_end"] else "reg")
    for j, row in enumerate(launch):
        row["data_type"] = "arrival" if j < boundary else "data_path"
    for row in capture:
        row["data_type"] = "required"
    info["launch_clock_rows"] = [] if info["input_start"] else launch[:boundary + 1]
    info["capture_clock_rows"] = capture
    info["rows"] = launch + capture
    info["io_delays"] = [(i, number(m[2], m[1])) for i, line in enumerate(lines)
                         if (m := re.match(rf"\s*[+-]\s*(Input|Output|External) Delay\s+({NUMBER})", line))]
    return info
