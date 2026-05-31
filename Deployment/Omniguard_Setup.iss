[Setup]
Password=omniadmin123
AppName=OmniGuard Endpoint
AppVersion=1.0
DefaultDirName={autopf}\OmniGuard
DefaultGroupName=OmniGuard
UninstallDisplayIcon={app}\service_watchdog.exe
Compression=lzma2
SolidCompression=yes
OutputBaseFilename=OmniGuard_Setup_v1
OutputDir=Output
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64

[Files]
; 1. Copy the main Watchdog engine and all its DLLs to the root directory
Source: "..\Employee_Endpoint\service_watchdog.dist\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; 2. Copy the UI module into a subfolder so the Watchdog can find it
Source: "..\Employee_Endpoint\notifier_ui.dist\*"; DestDir: "{app}\notifier_ui.dist"; Flags: ignoreversion recursesubdirs createallsubdirs

[Run]
; Install the Windows Service
Filename: "{app}\service_watchdog.exe"; Parameters: "install"; Flags: runhidden waituntilterminated
; Start the Windows Service immediately
Filename: "{app}\service_watchdog.exe"; Parameters: "start"; Flags: runhidden waituntilterminated

[UninstallRun]
; Stop the service before deleting files
Filename: "{app}\service_watchdog.exe"; Parameters: "stop"; Flags: runhidden waituntilterminated
; Remove the service from the registry
Filename: "{app}\service_watchdog.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated

[Code]
function AskUninstallPassword(): Boolean;
var
  Form: TSetupForm;
  OKButton, CancelButton: TNewButton; // Changed to TNewButton for Inno Setup 6
  PwdEdit: TNewEdit;                  // Changed to TNewEdit
begin
  Result := False;
  Form := TSetupForm.Create(nil);
  try
    Form.ClientWidth := ScaleX(256);
    Form.ClientHeight := ScaleY(100);
    Form.Caption := 'OmniGuard Security';
    Form.Position := poScreenCenter;

    // Password Edit Field (masks with asterisks)
    PwdEdit := TNewEdit.Create(Form);
    PwdEdit.Parent := Form;
    PwdEdit.Width := ScaleX(210);
    PwdEdit.Left := ScaleX(23);
    PwdEdit.Top := ScaleY(20);
    PwdEdit.PasswordChar := '*'; // This is the actual correct Delphi property!

    // OK Button
    OKButton := TNewButton.Create(Form);
    OKButton.Parent := Form;
    OKButton.Caption := 'OK';
    OKButton.Left := ScaleX(80);
    OKButton.Top := ScaleY(60);
    OKButton.ModalResult := mrOk;
    OKButton.Default := True;

    // Cancel Button
    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Caption := 'Cancel';
    CancelButton.Left := ScaleX(160);
    CancelButton.Top := ScaleY(60);
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;

    // Show form and check password
    if Form.ShowModal = mrOk then
    begin
      if PwdEdit.Text = 'omniadmin123' then
        Result := True
      else
        MsgBox('Invalid password! Uninstallation aborted.', mbError, MB_OK);
    end;
  finally
    Form.Free;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := AskUninstallPassword();
end;
