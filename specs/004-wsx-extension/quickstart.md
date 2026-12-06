# Hướng dẫn nghiệm thu 004

Các lệnh build và giao diện dưới đây là yêu cầu của bản triển khai 004. Baseline CLI dùng [hướng dẫn 003](../003-wsx-sequential-runner/quickstart.md).

## 1. Chuẩn bị và đóng gói

1. Chuẩn bị VS Code Desktop, Node/npm theo gói extension, Python 3.12 trở lên, Git, OpenSSH, bản checkout wsx tin cậy cho fixture và bộ wheel nội bộ cho luồng cài thật. Đo ca cài đầu trên hồ sơ VS Code sạch.
2. Từ gốc repo chạy bộ kiểm thử CLI theo hướng dẫn 003. Trong `extensions/vscode-wsx/` chạy `npm ci`, `npm run check`, `npm test`, `npm run test:host` và `npm run package`. Các script 004 phải có đầu ra và mã thoát rõ ràng. `npm run package` tạo một VSIX để cài thử.
3. Cài gói bằng `code --install-extension <đường-dẫn-vsix>` hoặc **Install from VSIX...**. Kiểm tra giao diện trên Windows và xác nhận Python, wsx và state-dir thuộc cùng máy.

## 2. Chạy mẫu Windows

1. Mở bảng wsx trong workspace tin cậy. Chọn **Thiết lập wsx** và checkout mẫu đã xác nhận. Kiểm tra cả đường cài mới lẫn chọn bản có sẵn. Ghi thời điểm bắt đầu cài và lúc có mã lượt cho SC-001.
2. Chọn **Chạy mẫu**. Kiểm tra bảng hiển thị đúng mã lượt, bước và trạng thái đang chạy. Thử tệp và thư mục có khoảng trắng hoặc tiếng Việt.
3. Tại `review-spec`, mở các tệp của snapshot. Sửa tệp tương ứng trong worktree mẫu và xác minh nội dung xem duyệt giữ nguyên. Khôi phục tệp về nội dung mẫu trước khi tiếp tục nếu cần. Xuất yêu cầu, ký bằng khóa demo với namespace `wsx-control`, rồi nộp. Xác nhận đúng mã quyết định được áp dụng.
4. Lặp bước duyệt cho `review-plan`. Đối chiếu kết quả `completed` gồm sáu bước, bốn gate và hai quyết định. Ghi số bước thao tác, thời gian cài và thời điểm thay đổi trạng thái. Đối chiếu độ trễ cập nhật theo SC-003.

## 3. Chạy lỗi và khôi phục

| Ca | Thao tác | Kết quả |
| --- | --- | --- |
| Thiếu điều kiện | Dùng hồ sơ chưa có chương trình phù hợp hoặc chọn bộ cài lỗi. | Biết mục cần sửa, thấy lỗi và kiểm tra lại được. |
| Workspace hạn chế | Mở repo ở Restricted Mode và thử đường vào lệnh cài hoặc chạy. | Tiến trình không được mở. |
| Mở lại | Reload cửa sổ khi lượt đang chạy hoặc đang chờ duyệt, rồi mở mã lượt đã biết. | Trở về cùng mã lượt và trạng thái từ CLI. |
| Khôi phục | Gián đoạn tiến trình mẫu rồi chọn **Tiếp tục** ở cùng state-dir. Thử đồng thời từ hai cửa sổ. | Runner giữ lịch sử và mức dùng. Lượt bị khóa hiển thị bận. |
| Lỗi kết nối | Làm cho `status` lỗi trong khi một trạng thái cũ đang hiển thị. | Thấy thời điểm đọc cuối cùng và dấu hiệu dữ liệu cũ. Sau khi phục hồi, bảng đọc lại được. |
| Duyệt sai | Nộp chữ ký sai, nộp yêu cầu cũ sau khi đích thay đổi và phát lại một yêu cầu hợp lệ. | Phiên bản hiện hành chờ quyết định hợp lệ. Quyết định đúng đích được áp dụng một lần. |
| Bàn giao hoặc từ chối | Chạy fixture bàn giao hoặc từ chối tại một điểm duyệt. | Hiển thị đúng kết quả và lý do. Bàn giao kèm thông tin người phụ trách hoặc bằng chứng cần bổ sung nếu runner cung cấp. |

## 4. Nghiệm thu lượt thật trên Windows và lưu kết quả

1. Sau khi hồ sơ Windows đạt các phép thử cách ly và chi phí trong [kế hoạch](plan.md#hồ-sơ-thực-thi-thật-trên-windows), đăng ký hồ sơ và chuẩn bị tác vụ nhỏ có quyết định thử nghiệm đã ký. Chọn host và state-dir trong bảng wsx, nhập tệp tác vụ, đọc tóm tắt và khởi chạy.
2. Lặp thao tác xem, ký và nộp tại hai điểm duyệt. Đối chiếu trạng thái, mức dùng, quyết định và biên nhận gate với CLI. Kiểm tra lượt tiếp tục sau khi tiến trình quan sát bị gián đoạn.
3. Lưu phiên bản VS Code và wsx, nền tảng, hash VSIX, kết quả kiểm tra tự động, mã lượt và ánh xạ kết quả sang SC-001 đến SC-005. Xác nhận chạy thật sau khi ca tương ứng hoàn tất.
