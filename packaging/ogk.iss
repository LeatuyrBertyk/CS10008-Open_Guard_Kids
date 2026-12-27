; ============================================================
; Bộ cài OGK cho máy của trẻ — Inno Setup 6.3 trở lên
; Biên dịch: packaging\build_windows.ps1 (truyền đường dẫn tuyệt đối qua /D...)
;
; Cài đặt:
;   - chương trình vào C:\Program Files\OGK (chỉ Administrators ghi được)
;   - OGK.exe --install: tạo C:\ProgramData\OGK + ACL, đăng ký và khởi động
;     service OGKAgent (LocalSystem, tự khởi động, tự chạy lại khi lỗi)
;   - biểu tượng khay tự chạy khi bất kỳ ai đăng nhập (HKLM\...\Run\OGKTray)
;   - Start menu: "Ghép đôi OGK"
; Gỡ cài đặt (Settings > Apps): OGK.exe --cleanup dừng/xóa service, trả DNS gốc,
; đóng khay; hỏi có xóa dữ liệu không. Không có cơ chế chống gỡ (danh mục cấm #2).
; ============================================================

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SrcDir
  #define SrcDir "..\..\dist\OGK"
#endif
#ifndef OutDir
  #define OutDir "..\..\dist"
#endif
#ifndef IconFile
  #define IconFile "ogk.ico"
#endif
#ifndef LicenseFile
  #define LicenseFile "DIEU_KHOAN.txt"
#endif

[Setup]
AppId={{3F6C2A8E-5B1D-4E7A-9C42-8D1E6B0A7F35}
AppName=OGK
AppVersion={#AppVersion}
AppVerName=OGK {#AppVersion}
AppPublisher=Nhóm đồ án CS10008
AppComments=Hỗ trợ phụ huynh quản lý thời gian dùng máy của trẻ, minh bạch với trẻ.
DefaultDirName={autopf}\OGK
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutDir}
OutputBaseFilename=OGK-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\OGK.exe
UninstallDisplayName=OGK - Quản lý thời gian dùng máy của trẻ
LicenseFile={#LicenseFile}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no

[Messages]
SetupAppTitle=Cài đặt OGK
SetupWindowTitle=Cài đặt %1
WelcomeLabel1=Chào mừng đến với bộ cài [name]
WelcomeLabel2=Bộ cài sẽ cài [name/ver] lên máy tính này.%n%nOGK hỗ trợ phụ huynh quản lý thời gian dùng máy của trẻ. Phần mềm luôn hiện biểu tượng chiếc khiên ở khay hệ thống để trẻ biết, và trẻ xem được cùng báo cáo như bố mẹ.%n%nCần có tài khoản phụ huynh trên máy chủ OGK và mã ghép đôi 8 ký tự lấy trên dashboard.
ClickNext=Bấm Tiếp để tiếp tục, hoặc Hủy để thoát.
WizardLicense=Điều kiện sử dụng
LicenseLabel=Vui lòng đọc kỹ trước khi tiếp tục.
LicenseLabel3=Đọc điều kiện sử dụng dưới đây. Bạn phải đồng ý trước khi cài đặt.
LicenseAccepted=Tôi là cha/mẹ/người giám hộ hợp pháp và &đồng ý
LicenseNotAccepted=Tôi &không đồng ý
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Bộ cài đã sẵn sàng cài [name] lên máy tính này.
ReadyLabel2a=Bấm Cài đặt để tiếp tục.
WizardInstalling=Đang cài đặt
InstallingLabel=Vui lòng chờ trong khi bộ cài cài [name] lên máy tính này.
FinishedHeadingLabel=Đã cài xong [name]
FinishedLabelNoIcons=Đã cài [name] lên máy tính này.%n%nBước tiếp theo: ghép máy này với tài khoản phụ huynh bằng cửa sổ "Ghép đôi OGK" (mở ngay bên dưới, hoặc tìm trong Start menu).
FinishedLabel=Đã cài [name] lên máy tính này.%n%nBước tiếp theo: ghép máy này với tài khoản phụ huynh bằng cửa sổ "Ghép đôi OGK" (mở ngay bên dưới, hoặc tìm trong Start menu).
ButtonNext=&Tiếp >
ButtonBack=< &Quay lại
ButtonCancel=Hủy
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ExitSetupTitle=Thoát cài đặt
ExitSetupMessage=Chưa cài xong. Nếu thoát bây giờ, phần mềm sẽ không được cài.%n%nThoát?
ConfirmUninstall=Gỡ hoàn toàn %1 khỏi máy này? DNS của máy sẽ được trả về như cũ.
UninstalledAll=Đã gỡ %1 khỏi máy tính. Nhớ bấm "Gỡ" thiết bị này trên dashboard của phụ huynh.

[CustomMessages]
OpenEnroll=Mở cửa sổ ghép đôi ngay
InstallFailed=Đã chép chương trình nhưng chưa khởi động được service OGKAgent (mã lỗi %1).%n%nHãy khởi động lại máy. Nếu vẫn lỗi, xem Event Viewer > Windows Logs > Application và C:\ProgramData\OGK\agent.log.
DeleteData=Xóa luôn dữ liệu OGK trên máy này (thông tin ghép đôi, luật đã lưu, sự kiện chưa gửi)?%n%nChọn Không nếu sẽ cài lại và muốn giữ ghép đôi.

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Ghép đôi OGK"; Filename: "{app}\OGK-GhepDoi.exe"; Comment: "Ghép máy này với tài khoản phụ huynh"

[Registry]
Root: HKLM; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "OGKTray"; ValueData: """{app}\OGK.exe"" --tray"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\OGK-GhepDoi.exe"; Description: "{cm:OpenEnroll}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\OGK.exe"; Parameters: "--cleanup --uninstalling"; Flags: runhidden waituntilterminated; RunOnceId: "OGKCleanup"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  R: Integer;
  OldExe: String;
begin
  Result := '';
  { Cài đè bản cũ: dừng service + đóng khay của bản cũ để thay được tệp }
  OldExe := ExpandConstant('{app}\OGK.exe');
  if FileExists(OldExe) then
    Exec(OldExe, '--cleanup', '', SW_HIDE, ewWaitUntilTerminated, R);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im OGK-GhepDoi.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  R: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Đang cài dịch vụ OGKAgent...';
    if not Exec(ExpandConstant('{app}\OGK.exe'), '--install', '', SW_HIDE, ewWaitUntilTerminated, R) then
      R := -1;
    if R <> 0 then
      MsgBox(FmtMessage(CustomMessage('InstallFailed'), [IntToStr(R)]), mbError, MB_OK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent()) then
    if MsgBox(CustomMessage('DeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{commonappdata}\OGK'), True, True, True);
end;
