# Nhật ký triển khai spec 004 qua wsx

## 2026-12-05 – Kiểm tra trước khi chạy

**Trạng thái** Chưa khởi chạy lượt thật. Mã dự kiến cho lượt mới là `spec-004`.

1. Kiểm tra checkout Windows. Nhánh `master` ở commit `8ed9cc4` và chỉ có một worktree. Bộ tài liệu 004 có đặc tả, kế hoạch, nghiên cứu, mô hình dữ liệu, hướng dẫn nghiệm thu và hợp đồng CLI. Git đang liệt kê các tài liệu này là chưa được theo dõi.
2. Rà soát điều kiện của Spec Kit. Checklist [yêu cầu](checklists/requirements.md) đạt 6/6 mục rà soát. Script `check_prerequisites.py --json --require-tasks --include-tasks` trả mã 1 vì chưa có `tasks.md` lúc kiểm tra đầu phiên.
3. Kiểm tra runner 003. `wsx.exe --help` chạy thành công từ `.venv`. Các cơ sở dữ liệu trạng thái sẵn có trong `.venv` và `.pytest_cache` chỉ có lượt trỏ tới `specs/demo` hoặc chưa có lượt. Không tìm thấy `linux-profile.json` hay `pilot-approval.json` trong workspace đã kiểm tra. `wsl.exe --status` trả mã 50 và `wsl.exe -l -q` trả mã 1, nên chưa xác minh được môi trường Linux cục bộ.
4. Chạy bộ hồi quy Python của runner 003. Lần đầu gặp `PermissionError: [WinError 5] Access is denied` khi pytest đọc thư mục tạm mặc định ngoài workspace. Chạy lại với `--basetemp` trong `.venv` đạt 53 ca, bỏ qua 3 ca và kết thúc với mã 0. Bộ kiểm thử có luồng CLI mẫu qua sáu bước, bốn gate và hai quyết định ký.

## 2026-12-05 – Kiểm tra host Linux

1. Kết nối SSH thành công tới host do người dùng cung cấp. Môi trường chạy Ubuntu 24.04 LTS, Python 3.12.3 và Git 2.43.0. Kernel trả Landlock ABI 4 và Python có `pidfd_open`. Đây là hai điều kiện của hồ sơ cách ly Linux. Kiểm tra cách ly đầy đủ còn cần Bubblewrap và tài khoản vận hành thường.
2. Trong `PATH` và các thư mục đã kiểm tra, chưa thấy `wsx`, Codex CLI, Bubblewrap, Node/npm, checkout dự án, cơ sở dữ liệu lượt, hồ sơ `linux-profile.json` hoặc quyết định `pilot-approval.json`. Chưa thấy tài khoản vận hành thường có UID từ 1000 đến 59999.
3. Lượt 004 vẫn ở bước chuẩn bị môi trường. Chờ xác định hồ sơ thử nghiệm đã có hoặc nguồn kiểm soát chi phí và quyết định thử nghiệm được ký để đăng ký hồ sơ mới.

## 2026-12-05 – Chuẩn bị môi trường chạy

1. Người dùng xác nhận chưa có hồ sơ thử nghiệm và yêu cầu tạo mới. Bắt đầu chuẩn bị tài khoản vận hành riêng cùng các phụ thuộc trên máy Linux.
2. Kiểm tra quyền tự động chặn lần gửi Git bundle vì gói có mã nguồn nội bộ và chưa có xác nhận rõ về dữ liệu gửi. Đã yêu cầu xác nhận cho bản chụp mã nguồn cần thiết và tài liệu 004, dự kiến loại trừ lịch sử Git và tệp kết nối.
3. Tạo tài khoản vận hành `wsxpilot` với UID 1000, shell `nologin` và thư mục trạng thái riêng `/var/lib/wsx-spec-004`. Cài Bubblewrap 0.9.0, `python3-venv`, Node 18.19.1 và npm 9.2.0 từ kho Ubuntu.
4. Thử tạo namespace bằng Bubblewrap dưới tài khoản `wsxpilot`. Lệnh trả mã 1 với `bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted`. Nhật ký kernel ghi AppArmor từ chối quyền `net_admin` trong namespace. Kiểm tra quyền tự động chặn việc áp dụng hồ sơ AppArmor `unconfined` riêng vì đây là thay đổi bảo mật bền vững chưa được duyệt cụ thể. [Chính sách namespace của Ubuntu 24.04](https://documentation.ubuntu.com/release-notes/24.04/)
5. Tải Codex CLI 0.174.0 vào vùng chuẩn bị của tài khoản `wsxpilot`. Xác nhận tệp native đã có. Theo chỉ đạo chuyển sang Windows, đóng SSH và giữ mã nguồn tại máy Windows. Các gói Linux và tài khoản đã tạo vẫn tồn tại trên host. Chưa đăng ký hồ sơ Linux hay khởi chạy lượt thực.

## 2026-12-05 – Chuyển sang triển khai thật trên Windows

1. Người dùng chọn bổ sung hồ sơ thực thi thật cho Windows cục bộ. Cập nhật đặc tả, kế hoạch và nghiệm thu theo lựa chọn này. Lập [danh sách công việc](tasks.md) cho bước triển khai extension.
2. Máy chạy Windows 10 Pro 22H2, build 19045, Codex CLI 0.173.0 và VS Code 1.149.0. MXC yêu cầu Windows 11 trên các build được hỗ trợ. Lệnh đọc tính năng Hyper-V và Windows Sandbox trả lỗi `The requested operation requires elevation.` [Tương thích sandbox Windows của Codex](https://learn.chatgpt.com/docs/windows/windows-sandbox#mxc-compatibility)
3. Kiểm tra sandbox bằng hai thư mục mẫu trong `.venv`. Chế độ `unelevated` chạy được lệnh chỉ đọc. Phép thử vùng ghi `:workspace` trả `PermissionError: [Errno 13] Permission denied` ngay khi tạo tệp trong vùng cấp quyền. Chế độ `elevated` có các tài khoản sandbox cục bộ, nhưng phép thử trả `windows sandbox failed: helper_unknown_error: setup refresh had errors` trước khi chạy chương trình mẫu. Tệp kiểm soát giữ nguyên nội dung sau cả hai lần thử.
4. Đọc quyền thừa kế của hai thư mục thử bằng `icacls`. Công cụ báo `The trust relationship between this workstation and the primary domain failed.` khi phân giải một số mục quyền. Cần quản trị viên kiểm tra kết nối tin cậy với domain và cấu hình sandbox. Chưa xác minh được lỗi domain có trực tiếp gây lỗi `setup refresh` hay không.
5. Chạy lại script kiểm tra điều kiện Spec Kit và bộ xác thực danh sách công việc của gate `wsx`. Cả hai đạt. Bộ xác thực đối chiếu 9 công việc với yêu cầu trong đặc tả, phạm vi ghi dự kiến và đồ thị phụ thuộc. Đây là kiểm tra tài liệu cục bộ.
6. Để chạy thật, cần xác minh cả vùng ghi, vùng bảo vệ, mạng và vòng đời tiến trình sau khi sandbox chạy được. Lượt thật còn cần nguồn API có kiểm soát chi phí, hạn mức được duyệt và khóa công khai của người phụ trách để chuẩn bị chữ ký `wsx-pilot`. [Kế hoạch hồ sơ Windows](plan.md#hồ-sơ-thực-thi-thật-trên-windows)

## 2026-12-05 – Tiếp tục triển khai và kiểm tra trên Windows

1. Người dùng xác nhận tiếp tục với các tiêu chí còn mở. Chạy lại `check_prerequisites.py --json --require-tasks --include-tasks` với thư mục 004. Kết quả trả đúng thư mục và đủ tài liệu đầu vào. Checklist yêu cầu đạt 6/6. Thực hiện tuần tự trên checkout hiện tại.
2. Bản wsx hiện tại đăng ký hồ sơ fixture và hồ sơ thật Linux. Từ Windows có thể nghiệm thu bằng fixture và bằng CLI thực tế. Lượt triển khai thật `spec-004` còn chờ hồ sơ Windows, kiểm tra cách ly và quyết định thử nghiệm có chữ ký.
3. T001–T005 bổ sung gói extension, bảng wsx với Workspace Trust, hai đường thiết lập, tác vụ mẫu và lưu tham chiếu trước khi khởi chạy. Bảng đọc trạng thái qua CLI theo chu kỳ 2 giây khi đang hiển thị, giữ checkpoint mới nhất và báo bản đọc cũ. Khi môi trường chặn kết nối mặc định tới npm với `EACCES`, lượt tải phụ thuộc công khai qua cơ chế cấp quyền hoàn tất và tạo lockfile.
4. T006–T007 bổ sung lệnh `review-snapshot`, trình đọc snapshot và luồng xuất yêu cầu, ký ngoài VS Code và nộp chữ ký. CLI đối chiếu đích và hash, giới hạn xem 1 MiB. Bảng dùng mã quyết định trong checkpoint để xác nhận yêu cầu đã áp dụng.
5. T008 bổ sung ca TypeScript và Extension Host cùng bộ hồi quy CLI. Ba ca TypeScript đạt ở lượt kiểm tra đầu. VS Code cài sẵn khởi động Extension Host thất bại do quyền AppContainer ở thư mục cài. Kiểm tra trên bản sao cục bộ để giữ quyền bản cài gốc.
6. T009 tạo được VSIX thử bằng `vsce`. Danh sách gói chỉ có manifest, hướng dẫn, biểu tượng và mã chạy extension. VSIX nội bộ phát cảnh báo thiếu tệp giấy phép. Cập nhật hướng dẫn tiếng Việt về cài đặt, duyệt và khôi phục.
7. Bộ kiểm tra snapshot đạt 4/4. Lượt mẫu chạy bằng `wsx.exe` đến `completed` qua sáu bước, bốn gate và hai quyết định ký. Các ca còn lại kiểm tra snapshot hỏng, tệp vượt 1 MiB và thư mục trạng thái chưa có cơ sở dữ liệu. Sửa ca thử ban đầu để đối chiếu đích duyệt và mã quyết định vì runner tiếp tục ghi nhịp trạng thái trong thời gian chờ ký.
8. Bản sao VS Code khởi động được Extension Host sau khi chạy bài kiểm thử ngoài sandbox của phiên làm việc. Ca đầu phát hiện Python trả mã 1 khi in đường dẫn mẫu tiếng Việt ra pipe trên Windows. Bật chế độ UTF-8 cho tiến trình tạo fixture và chạy lại. Việc cấp quyền đọc AppContainer chỉ được thử trên bản sao VS Code trong workspace.
9. Kiểm thử gián đoạn bằng cách dừng cứng tiến trình đã nhận `handed_off` với lý do `missing_evidence`. Chạy lại bằng cơ chế gián đoạn của fixture ở bước `plan` để runner lưu bằng chứng đối soát. Extension Host khôi phục đúng mã lượt và mã lần thử, giữ lịch sử và mức dùng, rồi nhận đủ hai quyết định ký.
10. Cài VSIX `wsx-internal.vscode-wsx@0.1.0` vào thư mục extension sạch của VS Code 1.149.0. SHA-256 của gói cuối là `A2308FCF2DD1D3E6531825A6A71936852C1588CA5A5067C4E6B372029C2BDF1C`. Kiểm thử Extension Host từ chính mã đã cài đạt ở cả workspace tin cậy và Restricted Mode. Lượt `ec1f5b9e-7eb7-41a2-856f-a7cce9142f51` đạt checkpoint 451. Từ lúc kiểm tra kết nối đến điểm chờ duyệt đầu tiên mất 10,338 giây. Hai trạng thái chờ duyệt đã có trong bảng khi phép đọc CLI đối chiếu trả về.
11. Lượt hồi quy Python cuối đạt 56 ca, bỏ qua 3 ca dành cho Linux và có một ca gate `bad-spec` hết thời gian chờ tiến trình sau 10 giây. Chạy riêng ca này với cùng mã nguồn đạt trong 3 giây. Kiểm tra tài liệu bằng script Spec Kit, bộ xác thực task của wsx và `git diff --check` đều đạt. Đối chiếu kho trạng thái của lượt Extension Host xác nhận `completed`, bốn biên nhận gate và hai quyết định.

### Đối chiếu tiêu chí

| Tiêu chí | Kết quả trên Windows |
| --- | --- |
| SC-001 | Đã cài VSIX trên hồ sơ sạch và có số đo tự động cho lượt mẫu. Còn phép đo với năm người thử. |
| SC-002 | Luồng mẫu hoàn tất sáu bước, bốn gate và hai quyết định ký. Hash của mỗi tệp xem duyệt khớp manifest. |
| SC-003 | Hai ca quan sát đạt ngưỡng 5 giây trong kiểm thử Extension Host. Tạo lại bộ quan sát từ tham chiếu đã lưu và dùng `resume` giữ đúng lượt, lần thử và mức dùng. |
| SC-004 | Đã kiểm tra chữ ký sai, đích snapshot cũ, nộp lặp, mã bận 5 và Restricted Mode. |
| SC-005 | VSIX cài được và chạy hoàn tất lượt mẫu. Lượt thật còn chờ hồ sơ Windows đã nghiệm thu và quyết định thử nghiệm có chữ ký. |

T001–T008 hoàn tất. T009 đã có VSIX, hướng dẫn vận hành và kết quả cài thử, còn hai tiêu chí nghiệm thu ngoài ca tự động. Sự đồng ý tiếp tục của người dùng được ghi riêng ở đầu lượt này.

## 2026-12-05 – Đóng gói lại VSIX

Chạy `npm run package` trên Windows. TypeScript biên dịch thành công. Gói `extensions/vscode-wsx/dist/vscode-wsx.vsix` phiên bản `0.1.0` chứa 10 tệp, dung lượng 15.769 byte. SHA-256 của gói mới là `39E67F308E49A79CBA6979DBE467C920132E6002A92EFF0F1D0E285995FE7B01`. Công cụ đóng gói báo thiếu tệp giấy phép và trả mã 0.
