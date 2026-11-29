@rem PDF Studio - a local-first desktop PDF workspace.
@rem
@rem Copyright (C) 2026 Sandeep Lohani
@rem
@rem This program is free software: you can redistribute it and/or modify
@rem it under the terms of the GNU Affero General Public License as published by
@rem the Free Software Foundation, either version 3 of the License, or
@rem (at your option) any later version.
@rem
@rem This program is distributed in the hope that it will be useful,
@rem but WITHOUT ANY WARRANTY; without even the implied warranty of
@rem MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
@rem GNU Affero General Public License for more details.
@rem
@rem You should have received a copy of the GNU Affero General Public License
@rem along with this program.  If not, see <https://www.gnu.org/licenses/>.

@echo off
rem Convenience wrapper for Windows.
rem
rem Prefers the "py" launcher (ships with python.org installers), then falls
rem back to "python" from the Microsoft Store alias or a custom install.

setlocal
set "LAUNCHER=%~dp0launcher.py"

where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%LAUNCHER%" %*
    exit /b %errorlevel%
)

where python >nul 2>nul
if not errorlevel 1 (
    python "%LAUNCHER%" %*
    exit /b %errorlevel%
)

echo PDF Studio: Python 3.11+ was not found on this system.
echo Install it from https://www.python.org/downloads/ and run this script again.
exit /b 1
