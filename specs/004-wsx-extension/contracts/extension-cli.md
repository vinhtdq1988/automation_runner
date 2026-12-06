# Hợp đồng extension và CLI 004

## Giao diện người dùng

| Vị trí | Nội dung và thao tác |
| --- | --- |
| Thiết lập | Host, trạng thái Python/Git/OpenSSH/wsx, chọn bản có sẵn, cài có hướng dẫn, kiểm tra lại. Hiển thị nguồn và vị trí cài trước khi chạy. |
| Lượt chạy | Chạy mẫu, chọn tệp tác vụ, khởi chạy sau xác nhận, mở lượt theo mã, làm mới, mở terminal hoặc tiếp tục khi phù hợp. Hiển thị mã, bước, trạng thái, thời điểm cập nhật, mức dùng trên giới hạn và bàn giao. |
| Chờ duyệt | Hiển thị tên bước, danh sách tệp và hash phiên bản. Cho phép mở bản chỉ đọc, xuất yêu cầu ký duyệt hoặc từ chối và nộp tệp chữ ký. |
| Chẩn đoán | Lỗi theo lệnh, mã thoát, thời điểm cập nhật và bước xử lý. Hiển thị tham chiếu runner trả về và liên kết hướng dẫn cho `revise` hoặc `resume-evidence`. |

Workspace chưa tin cậy chỉ hiển thị hướng dẫn và trạng thái cần cấp quyền. Chỉ thực thi chương trình người dùng đã chọn trên đúng host. Mọi đường dẫn chuyển thành đối số riêng. Thao tác chạy và ký không tự động kích hoạt khi mở workspace. Nhật ký giao diện chỉ lưu thông tin chẩn đoán cần thiết, tránh nội dung chữ ký, khóa, token và nội dung snapshot.

## Lệnh 003 dùng lại

- `start --task FILE --run-id ID` và `resume --run ID` chạy qua Process Task. Xem mã thoát và đối chiếu lại bằng `status`.
- `status --run ID` là nguồn cho tiến độ, mức dùng, đích hiện hành và bàn giao. Bỏ phản hồi cũ hơn checkpoint đang hiển thị. Khi đọc lỗi hoặc hết thời gian chờ, giữ bản đọc gần nhất và đánh dấu cũ.
- `request --run ID --action approve|reject --out FILE` xuất tệp mới. So sánh `run_id`, `target_id` và `version_digest` trong tệp với bản đang hiển thị trước khi hướng dẫn ký. Nếu lệch, yêu cầu tải lại.
- Người phụ trách ký tệp bằng `ssh-keygen -Y sign -n wsx-control` theo hướng dẫn của 003, sau đó extension gọi `submit --request FILE --signature FILE`. Chỉ hiển thị đã áp dụng khi `checkpoint.decision_ids` chứa `request_id` tương ứng. Mã thoát `0` từ `submit` có thể mới xác nhận đã nhận yêu cầu.
- Lỗi `2`, từ chối `3`, bàn giao `4`, bận `5` hiện theo hợp đồng 003. Runner giải quyết tranh chấp khóa, phát lại chữ ký và hiệu lực đích.

## Lệnh chỉ đọc bổ sung

```text
wsx --state-dir DIR review-snapshot --run ID --target TARGET --version SHA256 [--path PATH]
```

- Không có `--path`, thành công trả một đối tượng JSON với `schema_version: 1`, `run_id`, `target_id`, `version_digest`, danh sách `files` có `path`, `sha256` và `size_bytes`.
- Có `--path`, thành công trả cùng định danh cùng `file` có `path`, `sha256`, `size_bytes` và `text` UTF-8. Đường dẫn phải trùng một mục trong manifest. Giới hạn đề xuất 1 MiB mỗi tệp xem trước. Tệp vượt giới hạn hoặc ngoài danh sách báo lỗi rõ ràng.
- Từ thư mục trạng thái hiện hữu, tìm snapshot bằng tham chiếu của đích duyệt trong dữ liệu wsx. Kiểm tra snapshot và hash tệp trước khi trả nội dung. Kiểm tra lại đích hiện tại sau khi đọc snapshot. Mã `2` kèm JSON lỗi cho đích đã đổi, thiếu snapshot, bằng chứng hỏng, đường dẫn sai hoặc UTF-8 không hợp lệ. Lệnh giữ nguyên checkpoint và quyết định.
- Extension kiểm tra `review-snapshot --help` trước khi bật nút duyệt, rồi kiểm tra `schema_version` khi đọc. Khi đang chạy bản 003, bảng có thể theo dõi lượt và hiển thị hướng dẫn thao tác CLI cho người phụ trách.

[Tham chiếu CLI 003](../../003-wsx-sequential-runner/contracts/cli.md) · [Mô hình dữ liệu](../data-model.md)
