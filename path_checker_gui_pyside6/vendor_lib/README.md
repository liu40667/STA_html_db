# PySide6 Vendor Lib

Put PySide6 runtime packages under the OS-specific folder:

- `mac_lib` for macOS.
- `linux_lib` for Linux.
- `windows_lib` for Windows, if needed later.

Example:

```bash
python3 -m pip install --target path_checker_gui_pyside6/vendor_lib/mac_lib PySide6
```

The launcher detects the current OS and adds the selected folder to `sys.path`
before importing PySide6. It also prints a startup log such as:

```text
[STA PySide bootstrap] system=Darwin machine=arm64 python=3.11 source=platform:Darwin vendor_lib=/.../vendor_lib/mac_lib exists=True
```

You can override the folder with `STA_PYSIDE_VENDOR_LIB=/path/to/vendor_lib`.
