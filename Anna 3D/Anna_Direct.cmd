@echo off
setlocal
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=2"
set "MKL_NUM_THREADS=1"
"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe" --factory-startup --disable-autoexec -t 2 "%~dp0Etapes_V2\07_Direct.blend" --python-exit-code 1 -P "%~dp0Animation_V2\direct_blender.py"
if errorlevel 1 pause
