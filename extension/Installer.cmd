@echo off
rem Installe l'extension Monteur Moodix dans DaVinci Resolve Studio (un lien vers ce dossier : les mises a jour suivent toutes seules).
set "S=%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support"
set "P=%S%\Workflow Integration Plugins"
if not exist "%~dp0WorkflowIntegration.node" copy "%S%\Developer\Workflow Integrations\Examples\SamplePlugin\WorkflowIntegration.node" "%~dp0" >nul
if not exist "%~dp0WorkflowIntegration.node" echo Module de Resolve introuvable : il faut DaVinci Resolve Studio installe. & pause & exit /b 1
if not exist "%P%" mkdir "%P%"
if exist "%P%\com.vaeloryne.monteur" rmdir "%P%\com.vaeloryne.monteur"
mklink /J "%P%\com.vaeloryne.monteur" "%~dp0."
echo.
echo Fait. Ferme et rouvre DaVinci Resolve, puis : Espace de travail ^> Integrations de workflows ^> Monteur Moodix
pause
