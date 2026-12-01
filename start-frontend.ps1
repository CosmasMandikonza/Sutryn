# Sutryn — Start Frontend (Windows PowerShell)
# Run from the repository root (requires backend running on port 8000)
cd frontend
node "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\OpenJS.NodeJS.LTS_Microsoft.Winget.Source_8wekyb3d8bbwe\node-v24.20.0-win-x64\node_modules\npm\bin\npm-cli.js" install --silent
node "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\OpenJS.NodeJS.LTS_Microsoft.Winget.Source_8wekyb3d8bbwe\node-v24.20.0-win-x64\node_modules\npm\bin\npm-cli.js" run dev
