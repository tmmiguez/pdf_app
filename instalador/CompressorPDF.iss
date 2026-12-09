; Instalador do Compressor de PDF (Inno Setup 6).
; Instala só para o usuário atual, sem pedir senha de administrador, em
; %LOCALAPPDATA%\Programs\Compressor de PDF. Gerado pelo GitHub Actions:
;   iscc /DVersao=0.4.3 instalador\CompressorPDF.iss
; Espera o programa já montado pelo PyInstaller em dist\CompressorPDF\ (modo pasta).

#ifndef Versao
  #define Versao "0.0.0"
#endif

[Setup]
; Não mude o AppId: é por ele que o Windows reconhece as atualizações do mesmo programa.
AppId={{6C1E2B53-4D0A-4E57-9E0B-6F2B7C1D9A10}
AppName=Compressor de PDF
AppVersion={#Versao}
AppVerName=Compressor de PDF {#Versao}
AppPublisher=Compressor de PDF
DefaultDirName={autopf}\Compressor de PDF
DefaultGroupName=Compressor de PDF
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=CompressorPDF-Instalador
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Compressor de PDF
UninstallDisplayIcon={app}\CompressorPDF.exe
CloseApplications=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[InstallDelete]
; Atualização: remove a versão anterior da pasta antes de copiar a nova.
Type: filesandordirs; Name: "{app}\_internal"

[UninstallDelete]
; Aviso criado pelo próprio programa na primeira abertura (ver pdf_app/desbloquear.py).
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\CompressorPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Compressor de PDF"; Filename: "{app}\CompressorPDF.exe"
Name: "{autodesktop}\Compressor de PDF"; Filename: "{app}\CompressorPDF.exe"; Tasks: atalho

[Run]
Filename: "{app}\CompressorPDF.exe"; Description: "Abrir o Compressor de PDF"; Flags: nowait postinstall skipifsilent
