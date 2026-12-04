# Hợp đồng CLI và phê duyệt

## Nhận tác vụ

`wsx --state-dir DIR start --task FILE [--run-id ID]` đọc tệp JSON mô tả tác vụ, xác minh điều kiện đầu vào và điều phối đến khi hoàn tất, bị từ chối hoặc bàn giao. CLI in một dòng JSON chứa `run_id` khi tạo lượt và dòng kết quả khi dừng. Nếu `--run-id` đã tồn tại, dùng `resume` cho lượt đó.

Tệp tác vụ có `schema_version: 1`, `task_id`, `description`, `repo`, `worktree`, `base_commit`, `feature_dir` tương đối, `allowed_paths`, `owner` và `execution_profile`. `limits` có `max_retries` nguyên không âm, `max_active_seconds` nguyên dương và `max_cost_microunits` nguyên dương cùng `currency`. Hồ sơ tin cậy phân giải các định danh người phụ trách, adapter, chính sách quyền, bộ giám sát và kiểm tra. Tác vụ chỉ được tham chiếu hồ sơ đã đăng ký.

Nếu tệp tác vụ khai báo `depends_on`, `start` trả mã `2` cùng lý do phạm vi 003 chưa hỗ trợ phụ thuộc giữa các tác vụ. Runner từ chối tại bước kiểm tra đầu vào, trước khi gọi bộ giám sát để mở phiên.

## Xem trạng thái và tiếp tục

| Lệnh, sau `wsx --state-dir DIR` | Kết quả |
| --- | --- |
| `status --run ID` | JSON gồm `run_id`, `state`, bước, lần thử và trạng thái job nếu có, mức dùng đã xác minh, giới hạn, checkpoint, đích duyệt hoặc nộp bản sửa đổi hiện tại và bàn giao gần nhất. Đích hiện tại nêu mã, hash phiên bản và các thao tác được phép. Mỗi kết quả đã xác minh có tham chiếu bằng chứng. |
| `resume --run ID` | Giành khóa theo lượt rồi đối chiếu và tiếp tục từ checkpoint. Với bàn giao do thiếu bằng chứng, cần yêu cầu tiếp tục có chữ ký đã nộp cho đúng `handoff_id`. Nếu khóa đang thuộc tiến trình khác, trả trạng thái đã lưu và mã bận. |
| `request --run ID --action approve\|reject\|revise\|resume-evidence --out FILE [--reason TEXT] [--evidence FILE]` | Xuất JSON để người phụ trách đọc và ký theo tình trạng hiện tại. `revise` và `resume-evidence` yêu cầu bằng chứng hoặc ứng viên sửa đổi để băm và tham chiếu trong yêu cầu. |
| `submit --request FILE --signature FILE [--evidence FILE]` | Lấy `run_id` từ nội dung ký. Xác minh chữ ký, đối chiếu điểm duyệt/bàn giao và kiểm tra hash bằng chứng rồi ghi yêu cầu nhận được. Runner giữ khóa áp dụng quyết định sau khi xác minh lại phiên bản, quyền, mức dùng và điều kiện tương ứng. |

Định dạng yêu cầu ký là JSON UTF-8, ký trên đúng nội dung đã xuất, với `schema_version`, `request_id`, `run_id`, `action`, `owner_id`, `target_id`, `version_digest` và tùy trường hợp có `reason`, `evidence_digest`. Dùng namespace OpenSSH `wsx-control` và danh sách khóa cho phép nằm ngoài worktree. ID yêu cầu chỉ được áp dụng một lần. Gửi lại cùng nội dung và chữ ký trả trạng thái đã ghi. Yêu cầu của người khác, bản cũ hoặc đích đã thay thế không cho phép chuyển bước.

Với `revise`, bằng chứng phải xác nhận phạm vi và nguồn của ứng viên mới. Dùng `version_digest` của đích hiện tại để ký yêu cầu, còn `evidence_digest` gắn với hồ sơ nộp bản sửa đổi. Runner thu hồi đích cũ khi lưu ý định chạy gate trên ứng viên đã xác minh. Gate đạt cấp `review_id` mới. Gate trượt giữ `awaiting_review` tại cùng bước. `status` trả đích mới gắn với hash ứng viên đã trượt và chỉ cho phép `revise` để người phụ trách nộp bản khác. Gate chưa xác minh dẫn đến bàn giao kèm phần bằng chứng cần bổ sung. Cả ba kết quả đều có 0 phiên AI mở từ thao tác `revise`.

Với `resume-evidence`, người phụ trách cung cấp thêm bằng chứng để xác minh danh tính phiên, đầu ra, mức dùng hoặc điều kiện an toàn còn thiếu. Lượt giữ nguyên ID, lịch sử và bộ đếm.

| Mã thoát | Kết quả |
| --- | --- |
| `0` | Hoàn tất lượt hoặc lệnh đọc, xuất hay nộp yêu cầu thành công. |
| `2` | Tham số hoặc yêu cầu không hợp lệ, gồm chữ ký sai hoặc phiên bản cũ đã nhận diện. |
| `3` | Lượt kết thúc vì người phụ trách từ chối. |
| `4` | Bàn giao, kể cả yêu cầu tiếp tục chưa đủ điều kiện. |
| `5` | Lượt đang được trình điều phối khác giữ khóa. |

Hồ sơ bước phải chặn quyền thực hiện merge, deploy và xóa theo hiến chương. Các thao tác này nằm ngoài tập lệnh của wsx trong phạm vi 003 và cần quyết định riêng của người phụ trách. Hai quyết định duyệt tài liệu chỉ áp dụng cho tài liệu tương ứng.

[Mô hình dữ liệu](../data-model.md) · [Hướng dẫn nghiệm thu](../quickstart.md)
