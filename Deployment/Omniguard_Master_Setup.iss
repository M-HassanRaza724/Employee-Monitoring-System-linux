[Setup]
AppName=OmniGuard Enterprise
AppVersion=1.0
DefaultDirName={commonappdata}\OmniGuard
DefaultGroupName=OmniGuard
UninstallDisplayIcon={app}\omniguard.ico
SetupIconFile=..\Employee_Endpoint\omniguard.ico
Compression=lzma2
SolidCompression=yes
OutputBaseFilename=OmniGuard_Enterprise_v1
OutputDir=Output
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64

[Types]
Name: "admin"; Description: "IT Administrator Command Center"
Name: "employee"; Description: "Employee Endpoint Sensor"

[Components]
Name: "admin_comp"; Description: "Admin Server and Dashboard"; Types: admin
Name: "employee_comp"; Description: "Background Sensor Service"; Types: employee

[Dirs]
Name: "{app}"; Permissions: users-modify

[Files]
; The shared icon file
Source: "..\Employee_Endpoint\omniguard.ico"; DestDir: "{app}"; Flags: ignoreversion

; 1. Admin Server Payload
Source: "..\Admin_Backend\main.dist\*"; DestDir: "{app}\Admin"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: admin_comp

; 2. Employee Sensor Payload
Source: "..\Employee_Endpoint\dist\service_watchdog\*"; DestDir: "{app}\Employee"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: employee_comp
Source: "..\Employee_Endpoint\config.ini"; DestDir: "{app}\Employee\_secure_data"; Flags: ignoreversion; Components: employee_comp
Source: "..\Employee_Endpoint\dist\notifier_ui\*"; DestDir: "{app}\Employee\UI_Module"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: employee_comp

[Icons]
; Creates a desktop shortcut for the Admin Server with the custom Icon
Name: "{commondesktop}\OmniGuard Command Center"; Filename: "{app}\Admin\OmniGuard_Server.exe"; IconFilename: "{app}\omniguard.ico"; Components: admin_comp

[Run]
; If Admin: Offer to launch the server immediately
Filename: "{app}\Admin\OmniGuard_Server.exe"; Description: "Launch OmniGuard Command Center"; Flags: nowait postinstall skipifsilent; Components: admin_comp

; If Employee: Install the Service, set up Auto-Recovery, and Start it
Filename: "{sys}\sc.exe"; Parameters: "create OmniGuardWatchdog binPath= ""{app}\Employee\service_watchdog.exe"" type= own start= auto"; Flags: runhidden; Components: employee_comp
Filename: "{sys}\sc.exe"; Parameters: "failure OmniGuardWatchdog actions= restart/10000/restart/10000/restart/10000 reset= 86400"; Flags: runhidden; Components: employee_comp
Filename: "{sys}\sc.exe"; Parameters: "start OmniGuardWatchdog"; Flags: runhidden; Components: employee_comp

[UninstallRun]
; Always try to safely stop and delete the service upon uninstallation
Filename: "{sys}\sc.exe"; Parameters: "stop OmniGuardWatchdog"; Flags: runhidden; RunOnceId: "StopService"
Filename: "{sys}\sc.exe"; Parameters: "delete OmniGuardWatchdog"; Flags: runhidden; RunOnceId: "DeleteService"

[Code]
var
  PasswordPage: TInputQueryWizardPage;

procedure InitializeWizard;
begin
  // Create a native wizard page that appears right after Component Selection
  PasswordPage := CreateInputQueryPage(wpSelectComponents,
    'OmniGuard Security', 'Command Center Access',
    'Please enter the Enterprise Admin Key to proceed:');
  
  // Add a password input field (True = masks characters with asterisks natively)
  PasswordPage.Add('Admin Password:', True);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  // Only show the password page if the Admin Command Center is selected!
  if PageID = PasswordPage.ID then
  begin
    if not IsComponentSelected('admin_comp') then
      Result := True // Skip if Employee
    else
      Result := False; // Show if Admin
  end
  else
    Result := False;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  
  // When they click Next on the Password page, verify the input!
  if CurPageID = PasswordPage.ID then
  begin
    if PasswordPage.Values[0] <> 'omniadmin123' then
    begin
      MsgBox('Incorrect Password. Installation blocked.', mbCriticalError, MB_OK);
      Result := False;
    end;
  end;
end;


