import sqlite3
import os
import shutil

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))

class DBHTMLBase:
    def __init__(self, output_dir: str, db_path: str):
        self.output_dir = output_dir
        self.db_path = db_path
        self.ensure_dirs()

    def get_connection(self):
        """Yields a sqlite3 connection. Can be used in context managers."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_dirs(self):
        dirs = [
            "reports",
            "js",
        ]
        for d in dirs:
            os.makedirs(os.path.join(self.output_dir, "python_proc", d), exist_ok=True)
        self.copy_static_assets()

    def copy_static_assets(self):
        # source_root is relative to where style.css is located, which is at python_proc/ (up 2 levels from here)
        source_root = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))
        assets = [
            ("style.css", "style.css"),
            (os.path.join("js", "sortTable.js"), os.path.join("js", "sortTable.js")),
            (os.path.join("js", "homeTable.js"), os.path.join("js", "homeTable.js")),
        ]

        for src_rel, dst_rel in assets:
            src = os.path.join(source_root, src_rel)
            dst = os.path.join(self.output_dir, "python_proc", dst_rel)
            if os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)

    def generate_page(self, title, content, breadcrumbs=None, relative_path=""):
        bc_html = ""
        if breadcrumbs:
            bc_links = []
            for label, link in breadcrumbs:
                if link:
                    bc_links.append(f'<a href="{relative_path}{link}">{label}</a>')
                else:
                    bc_links.append(f"<span>{label}</span>")
            bc_html = f'<div class="breadcrumb">{" / ".join(bc_links)}</div>'
        else:
            bc_html = '<div class="breadcrumb"><span>Home</span></div>'

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <link rel="stylesheet" href="{relative_path}style.css">
    <script src="{relative_path}js/sortTable.js"></script>
    <script src="{relative_path}js/homeTable.js"></script>
</head>
<body>
    {bc_html}
    <header>
        <h1>{title}</h1>
    </header>
    <main>
        {content}
    </main>
</body>
</html>
"""

    def generate_summary_table(self, data_list, headers):
        rows = []
        for row in data_list:
            cols = []
            for item in row:
                status_class = ""
                if isinstance(item, (int, float)):
                    if item < 0:
                        status_class = "fail"
                    elif item == 0:
                        status_class = "pass"
                elif isinstance(item, str) and (item.startswith("-") or item.startswith("0")):
                    try:
                        f = float(item.split()[0])
                        if f < 0:
                            status_class = "fail"
                        elif f == 0:
                            status_class = "pass"
                    except Exception:
                        pass
                cols.append(f'<td class="{status_class}">{item}</td>')
            rows.append(f"<tr>{''.join(cols)}</tr>")

        header_html = "".join([f"<th>{h}</th>" for h in headers])
        return f"""
<div class="table-container">
    <table>
        <thead><tr>{header_html}</tr></thead>
        <tbody>{''.join(rows)}</tbody>
    </table>
</div>
"""

    @staticmethod
    def _status_class(value):
        try:
            return "fail" if float(value) < 0 else "pass"
        except (ValueError, TypeError):
            return ""

    @staticmethod
    def _normalize_block_key(block_name):
        return str(block_name).strip().lower()

    @staticmethod
    def _view_sort_key(view_name):
        view_str = str(view_name).strip()
        if view_str.isdigit():
            return (0, int(view_str))
        return (1, view_str)

    @staticmethod
    def _format_view_id(view_name):
        view_str = str(view_name).strip()
        if view_str.isdigit():
            return view_str.zfill(3)
        return view_str

    def _format_slack_pair_cell(self, setup_wns, hold_wns):
        try:
            setup_str = f"{float(setup_wns):.4f}"
            setup_class = self._status_class(setup_wns)
        except (ValueError, TypeError):
            setup_str = "-"
            setup_class = ""
            
        try:
            hold_str = f"{float(hold_wns):.4f}"
            hold_class = self._status_class(hold_wns)
        except (ValueError, TypeError):
            hold_str = "-"
            hold_class = ""
            
        return (
            f'<span class="{setup_class}">{setup_str}</span> / '
            f'<span class="{hold_class}">{hold_str}</span>'
        )

    def _format_single_metric_cell(self, value, metric_type, href=None):
        if metric_type == "cnt":
            try:
                v = int(value)
                status_class = "fail" if v > 0 else "pass"
                value_str = f"{v}"
            except (ValueError, TypeError):
                value_str = "-"
                status_class = ""
        else:
            try:
                v = float(value)
                status_class = self._status_class(v)
                value_str = f"{v:.4f}"
            except (ValueError, TypeError):
                value_str = "-"
                status_class = ""
                
        inner = f'<span class="{status_class}">{value_str}</span>'
        if href:
            if metric_type == "cnt" and (value_str == "-" or int(value) <= 0):
                return inner
            return f'<a href="{href}">{inner}</a>'
        return inner
