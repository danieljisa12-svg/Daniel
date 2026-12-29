; Instalador de Windows (Inno Setup 6) – Archivo Cronológico · Hermanos Jiménez 2004 S.L.
; Se compila con:  iscc /DAppVersion=0.6.0 packaging\instalador.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{CDE552FE-2630-44A7-AECD-E06379043A9E}
AppName=Archivo Cronológico HJ
AppVersion={#AppVersion}
AppPublisher=Hermanos Jiménez 2004 S.L.
DefaultDirName={autopf}\ArchivoCronologicoHJ
DefaultGroupName=Archivo Cronológico HJ
DisableProgramGroupPage=yes
; Sin permisos de administrador: se instala para el usuario actual.
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Instalar_ArchivoCronologico_{#AppVersion}
SetupIconFile=icono.ico
UninstallDisplayIcon={app}\ArchivoCronologico.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"
Name: "inicio"; Description: "Abrir el programa al encender el ordenador (para que vigile la carpeta del escáner)"; GroupDescription: "Inicio automático:"

[Files]
Source: "..\dist\ArchivoCronologico\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Archivo Cronológico HJ"; Filename: "{app}\ArchivoCronologico.exe"
Name: "{autodesktop}\Archivo Cronológico HJ"; Filename: "{app}\ArchivoCronologico.exe"; Tasks: escritorio
Name: "{userstartup}\Archivo Cronológico HJ"; Filename: "{app}\ArchivoCronologico.exe"; Tasks: inicio

[Run]
Filename: "{app}\ArchivoCronologico.exe"; Description: "Abrir el Archivo Cronológico ahora"; Flags: nowait postinstall skipifsilent

; Los datos (base de datos, copias de seguridad, registro, ajustes) están en
; %LOCALAPPDATA%\HJArchivo y NO se borran al desinstalar.
