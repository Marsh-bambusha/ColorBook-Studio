# Windows portable releases

Use a Windows x64 Python 3.12 environment with requirements-build.txt installed.

```powershell
.\scripts\build_windows.ps1 -Python path-to-python.exe -BuildRoot path-to-build-drive
```

The script creates an extracted portable build, a ZIP and a SHA-256 checksum. Extract the archive
to a fresh folder, point COLORBOOK_LIBRARY at an empty test directory, and verify startup, import,
editing, and export before publication. Run the extracted executable with --self-test and an
absolute report path to verify bundled image, SQLite and PDF dependencies. Check the test workflow and the intended account and
commit attribution. Verify downloadable artifacts after publishing.
