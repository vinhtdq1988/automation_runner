# Mô hình dữ liệu 004

| Thực thể | Trường chính | Quy tắc |
| --- | --- | --- |
| Kết nối | Host, thư mục workspace đã chọn, đường dẫn wsx tuyệt đối, state-dir, nguồn cài và chế độ mẫu/thật | Xác nhận lại nếu đổi host, tệp thực thi hoặc state-dir. Chọn tệp thực thi từ cấu hình cấp người dùng hoặc vùng lưu trữ extension, với xác nhận người dùng trên host tương ứng. |
| Tham chiếu lượt | Host, state-dir, run-id, nhãn tác vụ tùy chọn | Bộ ba host, state-dir và run-id là khóa. Lưu trước khi gọi `start` để có thể dò lại nếu cửa sổ đóng. Chỉ đánh dấu đã tạo sau khi xác minh bằng CLI. |
| Trạng thái quan sát | Run-id, step-id, state, attempt, checkpoint sequence, usage, limits, kết quả đọc gần nhất, handoff | Đầu vào là JSON của `status`. Dùng sequence để bỏ phản hồi cũ của cùng lượt. Khi mất kết nối, đánh dấu bản đọc gần nhất là cũ. |
| Phiên bản duyệt | Run-id, target-id, version digest, danh sách tệp đã xác minh, thao tác được phép | Chỉ mở qua wsx từ đúng đích hiện tại. Tệp được hiển thị dưới dạng văn bản chỉ đọc trong VS Code. |
| Yêu cầu ký | Run-id, request-id, target-id, version digest, action, vị trí tệp xuất, vị trí chữ ký nếu người dùng chọn | Tệp xuất do CLI tạo. Khóa riêng thuộc người phụ trách. Đổi đích làm mất hiệu lực lựa chọn hiện tại trong giao diện. |

## Chuyển trạng thái trên giao diện

1. Kết nối chuyển từ chưa thiết lập sang sẵn sàng sau khi kiểm tra wsx trên đúng host. Thiếu điều kiện hoặc đổi máy quay lại bước kiểm tra.
2. Lượt từ đang xác minh sang trạng thái runner cung cấp. Đóng bảng hoặc mất kết nối chỉ làm ngừng quan sát. Khi thấy mã bận, hiển thị checkpoint nếu có và tiếp tục quan sát.
3. Yêu cầu duyệt chuyển qua đang xem snapshot, đã xuất, đã nộp và đã áp dụng. Hiển thị trạng thái bị từ chối hoặc hết hiệu lực nếu runner trả lỗi hoặc đổi đích mà checkpoint thiếu mã quyết định tương ứng.
4. Extension giữ tham chiếu lượt và tệp yêu cầu khi người dùng chủ động tạo. Nội dung snapshot để xem được giữ trong bộ nhớ. Mức dùng, bằng chứng, lịch sử và quyết định thuộc runner.
