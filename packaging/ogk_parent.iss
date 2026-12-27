; ============================================================
; Bộ cài "OGK Phụ huynh" cho máy Windows của bố mẹ — Inno Setup 6.3 trở lên
; Biên dịch: packaging\build_windows.ps1 -Target parent
;
; Cài đặt:
;   - chương trình vào C:\Program Files\OGK Phu huynh
;   - tự chạy khi bố mẹ đăng nhập (HKCU\...\Run\OGKPhuHuynh) — chạy bằng tài
;     khoản của bố mẹ, không phải service; dữ liệu ở %LOCALAPPDATA%\OGK-PhuHuynh
;   - luật tường lửa cho OGK-PhuHuynh.exe, TCP 8000, chỉ máy trong mạng nội bộ
;     (remoteip=localsubnet) — máy của con kết nối vào
;   - Start menu: "OGK Phụ huynh" và "Tắt OGK Phụ huynh" (dừng máy chủ)
; Gỡ cài đặt: dừng ứng dụng, xóa luật tường lửa + mục tự chạy. GIỮ dữ liệu
; (tài khoản, lịch sử, chứng chỉ — cài lại thì máy con không phải ghép lại).
; ============================================================

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SrcDir
  #define SrcDir "..\..\dist\OGK-PhuHuynh"
#endif
#ifndef OutDir
  #define OutDir "..\..\dist"
#endif
#ifndef IconFile
  #define IconFile "ogk_parent.ico"
#endif
#ifndef LanPort
  #define LanPort "8000"
#endif

[Setup]
AppId={{9B2E4D17-6A3C-4F85-B1E0-27C5D8A9F416}
AppName=OGK Phụ huynh
AppVersion={#AppVersion}
AppVerName=OGK Phụ huynh {#AppVersion}
AppPublisher=Nhóm đồ án CS10008
AppComments=Máy chủ OGK + bảng điều khiển cho bố mẹ: quản lý thời gian dùng máy của con.
DefaultDirName={autopf}\OGK Phu huynh
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutDir}
OutputBaseFilename=OGK-PhuHuynh-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\OGK-PhuHuynh.exe
UninstallDisplayName=OGK Phụ huynh - máy chủ và bảng điều khiển
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no

[Messages]
SetupAppTitle=Cài đặt OGK Phụ huynh
SetupWindowTitle=Cài đặt %1
WelcomeLabel1=Chào mừng đến với bộ cài [name]
WelcomeLabel2=Bộ cài sẽ cài [name/ver] lên máy tính của bố mẹ.%n%nMáy này sẽ là MÁY CHỦ của gia đình: máy của con kết nối vào đây để nhận luật và gửi yêu cầu. Nên để máy này bật và cùng mạng Wi-Fi/LAN với máy của con.%n%nSau khi cài: tạo tài khoản phụ huynh, thêm hồ sơ của con, rồi ghép máy của con (cài OGK-Setup.exe trên máy con).
ClickNext=Bấm Tiếp để tiếp tục, hoặc Hủy để thoát.
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Bộ cài đã sẵn sàng cài [name] lên máy tính này.
ReadyLabel2a=Bấm Cài đặt để tiếp tục. Bộ cài sẽ mở cổng {#LanPort} trên tường lửa cho các máy trong mạng nội bộ.
WizardInstalling=Đang cài đặt
InstallingLabel=Vui lòng chờ trong khi bộ cài cài [name] lên máy tính này.
FinishedHeadingLabel=Đã cài xong [name]
FinishedLabelNoIcons=Đã cài [name].%n%nỨng dụng chạy ở khay hệ thống (biểu tượng chiếc khiên xanh lá) và tự chạy mỗi khi bạn đăng nhập Windows.
FinishedLabel=Đã cài [name].%n%nỨng dụng chạy ở khay hệ thống (biểu tượng chiếc khiên xanh lá) và tự chạy mỗi khi bạn đăng nhập Windows.
ButtonNext=&Tiếp >
ButtonBack=< &Quay lại
ButtonCancel=Hủy
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ExitSetupTitle=Thoát cài đặt
ExitSetupMessage=Chưa cài xong. Nếu thoát bây giờ, phần mềm sẽ không được cài.%n%nThoát?
ConfirmUninstall=Gỡ %1 khỏi máy này? Máy của con sẽ không kết nối được tới máy chủ nữa.
UninstalledAll=Đã gỡ %1.%n%nDữ liệu (tài khoản, lịch sử, chứng chỉ) vẫn giữ trong thư mục AppData\Local\OGK-PhuHuynh của tài khoản Windows đã dùng ứng dụng — cài lại thì dùng tiếp được, máy của con không phải ghép lại. Muốn xóa hẳn thì xóa thư mục đó.

[CustomMessages]
OpenApp=Mở OGK Phụ huynh ngay

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\OGK Phụ huynh"; Filename: "{app}\OGK-PhuHuynh.exe"; Comment: "Bảng điều khiển OGK của bố mẹ"
Name: "{autodesktop}\OGK Phụ huynh"; Filename: "{app}\OGK-PhuHuynh.exe"; Comment: "Bảng điều khiển OGK của bố mẹ"
Name: "{autoprograms}\Tắt OGK Phụ huynh"; Filename: "{app}\OGK-PhuHuynh.exe"; Parameters: "--quit"; Comment: "Dừng máy chủ OGK trên máy này"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "OGKPhuHuynh"; ValueData: """{app}\OGK-PhuHuynh.exe"""; Flags: uninsdeletevalue

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""OGK Phu huynh"""; Flags: runhidden waituntilterminated
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""OGK Phu huynh"" dir=in action=allow program=""{app}\OGK-PhuHuynh.exe"" protocol=TCP localport={#LanPort} remoteip=localsubnet profile=any"; Flags: runhidden waituntilterminated; StatusMsg: "Đang mở cổng {#LanPort} cho mạng nội bộ..."
; Chạy bằng tài khoản ĐÃ mở bộ cài (không chạy với quyền admin) → dữ liệu vào %LOCALAPPDATA% của bố mẹ
Filename: "{app}\OGK-PhuHuynh.exe"; Description: "{cm:OpenApp}"; Flags: postinstall nowait skipifsilent runasoriginaluser

[UninstallRun]
; Tắt gọn trước (dừng Uvicorn, đóng SQLite), taskkill chỉ là dự phòng
Filename: "{app}\OGK-PhuHuynh.exe"; Parameters: "--quit --silent"; Flags: runhidden waituntilterminated; RunOnceId: "OGKParentQuit"
; L17: [Registry] uninsdeletevalue chỉ xóa HKCU của tài khoản chạy bộ gỡ; app tự ghi Run vào HKCU
; của tài khoản bố mẹ (có thể khác) → xóa ở mọi hồ sơ đang nạp, chỉ mục trỏ tới đúng tệp này
Filename: "{app}\OGK-PhuHuynh.exe"; Parameters: "--remove-autostart"; Flags: runhidden waituntilterminated; RunOnceId: "OGKParentAutostart"
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im OGK-PhuHuynh.exe"; Flags: runhidden waituntilterminated; RunOnceId: "OGKParentKill"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""OGK Phu huynh"""; Flags: runhidden waituntilterminated; RunOnceId: "OGKParentFirewall"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  R: Integer;
begin
  Result := '';
  { Cài đè bản cũ: dừng ứng dụng đang chạy để thay được tệp (dữ liệu không đổi).
    Tắt gọn bằng --quit dưới tài khoản của bố mẹ (đúng thư mục dữ liệu), rồi taskkill dự phòng }
  if FileExists(ExpandConstant('{app}\OGK-PhuHuynh.exe')) then
    ExecAsOriginalUser(ExpandConstant('{app}\OGK-PhuHuynh.exe'), '--quit --silent', '', SW_HIDE, ewWaitUntilTerminated, R);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im OGK-PhuHuynh.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
end;
