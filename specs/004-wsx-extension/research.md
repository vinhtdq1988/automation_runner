# Nghiên cứu thiết kế 004

## Giao diện và môi trường

**Quyết định**. Chọn VS Code Desktop làm giả định cho 004. Dùng bảng bên với Tree View, các lệnh theo ngữ cảnh, Quick Pick và trình soạn thảo chỉ đọc. Gói VSIX phục vụ cài thử nội bộ. Extension chạy trên host chứa wsx, tệp tác vụ và state-dir.

**Căn cứ**. README đã có luồng dùng hai terminal và tệp đầu ra để duyệt. Bảng bên gom trạng thái và thao tác tại nơi người dùng xem tệp. VS Code cung cấp Tree View và Workspace Trust. Nghiệm thu 004 diễn ra trên Windows cục bộ. [Tree View](https://code.visualstudio.com/api/extension-guides/tree-view) · [Đóng gói VSIX](https://code.visualstudio.com/api/working-with-extensions/publishing-extension)

**Phương án đã xem xét**. Extension Spec Kit cùng loại với `assess` phù hợp bổ sung lệnh workflow. TUI trong terminal giữ ít phụ thuộc. Ứng dụng web cục bộ cần thêm vòng đời dịch vụ và xử lý kết nối tới CLI. Mục tiêu thao tác trong trình soạn thảo nghiêng về VS Code.

## Cài đặt

**Quyết định**. Cung cấp hai đường vào. Kết nối bản có sẵn qua trình chọn tệp thực thi và kiểm tra lại, hoặc chọn Python tin cậy, xác nhận nguồn và cài bằng quy trình venv/pip có hiển thị tiến độ. Chọn thư mục cài từ vùng dữ liệu của người dùng. Bản thử thực tế nhận một bộ wheel tin cậy của wsx và phụ thuộc, cài offline bằng `pip --no-index` từ bộ gói người phụ trách chuẩn bị. Luồng mẫu hỗ trợ chọn checkout wsx tin cậy và chạy theo kiểu cài editable trong README, vì fixture mẫu nằm trong `tests/fixtures/` và wheel hiện chỉ đóng gói `src/wsx`.

**Căn cứ**. Hai luồng giữ được đường cài hiện có và cho phép dùng bản wsx đã chuẩn bị. Các tệp thực thi, nguồn cài và lựa chọn host do người dùng xác nhận sau khi workspace đã được tin cậy. [Workspace Trust](https://code.visualstudio.com/api/extension-guides/workspace-trust) · [README](../../README.md)

**Phương án đã xem xét**. Tải mã qua mạng lúc mở workspace làm hành vi cài khó dự đoán. Đóng gói kèm Python và công cụ Linux làm tăng công sức phân phối đa nền tảng.

## Phiên vận hành

**Quyết định**. Gọi CLI theo mảng đối số. Dùng VS Code Process Task cho `start` và `resume` để người dùng có terminal và mã thoát. Tạo mã lượt trước khi gọi start và dùng `status` độc lập để cập nhật bảng. Lưu khóa tham chiếu gồm host, state-dir và run-id. Trên Windows, người dùng chọn fixture hoặc hồ sơ thật khi hồ sơ đó đã qua nghiệm thu. Việc tải lại bảng chỉ đọc lại trạng thái. Người dùng chủ động gọi tiếp tục khi cần.

**Căn cứ**. `start` chờ hết lượt kể cả lúc chờ duyệt, còn `status` có thể đọc từ tiến trình khác. Runner quyết định khóa, ngân sách và khả năng tiếp tục. Nhập mã lượt hỗ trợ trường hợp CLI được khởi chạy bên ngoài hoặc mất cấu hình theo dõi trong extension. [Hợp đồng CLI 003](../003-wsx-sequential-runner/contracts/cli.md)

**Phương án đã xem xét**. Đọc SQLite nối trực tiếp giao diện với cấu trúc nội bộ. Dịch vụ nền riêng làm tăng chi phí điều phối vòng đời và khóa.

## Duyệt đúng phiên bản

**Quyết định**. Thêm một lệnh CLI chỉ đọc cho snapshot của đích hiện hành. Dùng phần lưu và xác minh snapshot đã có, đối chiếu mã đích và hash trước khi hiển thị hoặc hướng dẫn ký. Giữ đúng byte tệp xuất bằng `request`, ký ngoài extension và nộp bằng `submit`. Trạng thái `received` cho biết đã nhận yêu cầu. Bảng chỉ báo đã áp dụng khi checkpoint ghi mã quyết định đó.

**Căn cứ**. Tệp worktree có thể khác bản đã qua gate. CLI 003 ghi danh sách đường dẫn và hash đích, đủ để nhận biết phiên bản nhưng chưa cung cấp nội dung qua giao thức dành cho giao diện. [Hợp đồng CLI 003](../003-wsx-sequential-runner/contracts/cli.md) · [Hợp đồng bổ sung 004](contracts/extension-cli.md)

**Phương án đã xem xét**. Mở tài liệu trực tiếp từ worktree phù hợp khi xem bản đang chỉnh sửa. Dùng tùy chọn duyệt hoàn toàn trong CLI giữ được chữ ký nhưng bỏ bước đọc bản duyệt bằng giao diện.

## Nghiệm thu bằng chính wsx

**Quyết định**. Xác minh bộ kiểm tra TypeScript trong worker cách ly trước khi đăng ký hồ sơ. Dùng bộ kiểm tra tự động bắt buộc cho gate. Chạy ca Extension Host, cài VSIX, lượt mẫu và lượt thật trên Windows.

**Căn cứ**. Worker 003 kiểm tra bản chụp kết hợp với commit cơ sở trong namespace cách ly. Chạy Extension Host và đóng gói trên máy nghiệm thu giúp đo được trải nghiệm và quyền môi trường thực tế. [Nghiệm thu 003](../003-wsx-sequential-runner/quickstart.md) · [Kiểm thử extension](https://code.visualstudio.com/api/working-with-extensions/testing-extension)
