# Mô hình dữ liệu 006

Các trường dưới đây là dữ liệu logic của runner. Kho SQLite lưu khóa và giao dịch. Snapshot, biên nhận và bằng chứng tiếp tục dùng cơ chế định danh theo lượt của 003–005.

Tên thực thể trong dấu backtick là định danh logic dùng khi đối chiếu công việc, độc lập với tên bảng SQLite.

## Danh mục và kế hoạch

| Thực thể | Trường chính | Quy tắc |
| --- | --- | --- |
| Ngữ cảnh kho `Context` | `context_id`, `workspace`, `execution_host`, `mode`, `state_dir` | Runner chuẩn hóa workspace và repo trên host. Extension giữ cả kết nối đã chọn khi nhận phản hồi. Mã từ kho hoặc workspace khác bị từ chối trong lệnh ghi. |
| Mục spec `SpecEntry` | `spec_id`, `context_id`, `display_name`, `source_kind`, `source_path`, `revision`, `archived_at` | Tên hiển thị có thể trùng. `source_kind` là `existing` hoặc `planned`. Đường dẫn nằm trong phạm vi repo. Trạng thái thiếu nguồn hoặc mất quyền là kết quả kiểm tra hiện hành. |
| Mục tác vụ `TaskEntry` | `task_ref_id`, `spec_id`, `display_name`, `task_path`, `revision`, `archived_at` | Thuộc một spec. Đường dẫn trỏ cấu hình tác vụ hợp lệ theo wsx. Cập nhật đường dẫn áp dụng cho lần lập kế hoạch và lượt mới. |
| Kế hoạch thực thi `ExecutionPlan` | `plan_id`, `spec_id`, `task_ref_id`, `input_digest`, `created_at`, `confirmed_at`, `inputs`, `steps`, `limits`, `source`, `destination` | `draft → confirmed`, với `confirmed_at` rỗng ở bản nháp. Nội dung bất biến từ lúc lưu. `steps` gồm gate, điểm duyệt và nhánh. `source` của spec có sẵn chứa commit, đường dẫn và hash. `destination` lấy từ adapter và cấu hình tác vụ. Tính `outdated` khi dữ liệu hiện hành lệch hash hoặc mất khả năng xác minh. Xác nhận lại yêu cầu tạo và xác nhận bản tương ứng với đầu vào mới. |
| Liên kết lượt `RunLink` | `run_id`, `spec_id`, `task_ref_id` nếu xác minh được, `plan_id` nếu có, `input_identity`, `link_kind`, `linked_at` | Liên kết tạo khi tiếp nhận hoặc qua thao tác kiểm tra lượt cũ. Lượt cũ có thể thiếu kế hoạch. Lưu danh tính gốc và nguồn lúc chạy bất kể thay đổi danh mục. |

Quan hệ chính là ngữ cảnh → spec → tác vụ → kế hoạch và liên kết lượt. Lượt trỏ đúng kế hoạch đã dùng. Lưu trữ spec xét toàn bộ lượt trong spec, kể cả lượt thuộc mục tác vụ đã lưu trữ. Lưu trữ tác vụ chỉ xét lượt thuộc tác vụ đó. Kiểm tra trạng thái và đánh dấu lưu trữ cùng giao dịch với ràng buộc tiếp nhận. Lượt chờ, đang dừng, đã dừng hoặc chưa xác minh xong đều chặn lưu trữ. Lượt bàn giao chặn lưu trữ khi luồng phục hồi vẫn có thể mở lại lượt. Khôi phục spec giữ dấu lưu trữ riêng của từng tác vụ. Khôi phục một tác vụ yêu cầu khôi phục spec cha trước.

## Lượt, yêu cầu và mốc dừng

| Thực thể | Trường chính | Quy tắc |
| --- | --- | --- |
| Yêu cầu ghi `WriteRequest` | `request_id`, `context_id`, `run_id` nếu có, `action`, `input_digest`, `expected_revision` khi hợp đồng yêu cầu, `outcome` | Khóa theo kho và `request_id`. Tra kết quả đã lưu trước khi so phiên bản. Dấu yêu cầu khác với cùng mã bị từ chối. Lệnh **Chạy** gắn mã lượt vào biên nhận tiếp nhận trong cùng giao dịch. |
| Điều khiển lượt `RunControl` | `run_id`, `stop_state`, `observation_revision`, `stop_request_id`, `pause_checkpoint` | Lưu cạnh trạng thái workflow. Tăng phiên bản quan sát khi điều khiển hoặc tiến trình thay đổi. Trạng thái hiển thị lấy từ cả hai nguồn. |
| Mốc dừng `PauseCheckpoint` | `run_id`, `checkpoint_version`, `step_id`, `source_step_id` nếu có, `operation_refs`, `review_refs`, `evidence_ids`, `usage`, `active_time_boundary` | Chỉ cấp mốc sau khi runner đối chiếu công việc, biên nhận và quyền sử dụng checkpoint. Giữ cấu hình hiệu lực, ý định phiên/gate, quyết định duyệt, snapshot, sổ tính giờ và chi phí. Ranh giới tính giờ ghi thời điểm UTC đóng đoạn gần nhất hoặc `null` nếu chưa mở đoạn tính giờ. |
| Quyết định và bằng chứng `DecisionEvent` | `run_id`, `step_id`, `attempt_id` hoặc `gate_execution_id` nếu có, `event_id`, `result`, `decision`, `reason`, `evidence_ids` | Đọc theo thứ tự sự kiện đã lưu. Loại quyết định gồm chuyển bước, thử lại, chờ duyệt, hoàn tất và bàn giao. Số lần thử AI dựa trên phiên thực sự mở. Nhập spec, chạy lại gate và duyệt lại có lịch sử riêng. |
| Biên nhận nhập spec `SpecImport` | `run_id`, `step_id`, `source_commit`, `source_path`, `source_digest`, `snapshot_ref` | Chỉ dùng ở nhánh nhập của bước `specify`. Gate và phục hồi đối chiếu tệp thường trong Git với snapshot của đúng lượt. Biên nhận có lịch sử riêng và không tăng số lần thử AI. |

### Chuyển trạng thái

1. Lượt `waiting_for_slot`, `launch_pending`, `running`, `gate_pending` hoặc `awaiting_review` có thể nhận yêu cầu dừng khi runner xác nhận đúng đích và có quyền. `stop_requested` hiển thị **Đang dừng**. Một lượt chưa có công việc ngoài kho có thể ghi luôn mốc `paused` trong giao dịch.
2. Sau khi tiếp nhận dừng, cấm mở phiên, mở gate mới, chuyển bước và áp dụng quyết định duyệt. Cho ghi các biên nhận của việc đã bắt đầu, cập nhật ngân sách và đối chiếu cấp worktree đang diễn ra. Gate đang chạy được chờ trong giới hạn hiện hành hoặc dừng bằng cơ chế có biên nhận. Nếu phiên đã kết thúc ngay trước khi nhận dừng, chấp nhận biên nhận kết thúc đã xác minh. Khi không chứng minh được trạng thái an toàn, ghi `handed_off` theo 003.
3. Khi đủ bằng chứng, chuyển `stop_requested → paused`. Giải phóng slot dựa trên biên nhận đúng phiên hoặc bằng chứng ý định chưa mở. Nếu lượt đã kết thúc trước khi lệnh có hiệu lực, trả trạng thái cuối đã lưu.
4. Khi chấp nhận tiếp tục, giữ mã lượt và khôi phục vị trí workflow. Dùng gate đã có kết quả hợp lệ để quyết định tiếp. Kiểm tra lại cùng lần thử nếu biên nhận và chính sách gate cho phép. Nếu còn đích duyệt, giữ bản có hiệu lực hoặc đối chiếu quyết định đã nộp qua luồng duyệt hiện có. Nếu chờ slot, đưa cùng mã vào lịch 005. Trường hợp thiếu bằng chứng chỉ mở lại bằng cơ chế có thẩm quyền của 003.
5. Thời gian đối chiếu trước mốc dừng được tính theo sổ giới hạn 003. Khoảng `paused` được loại trừ. Tiếp tục chỉ mở đoạn tính giờ mới khi runner bắt đầu công việc tính thời gian. Mức chi phí, lần thử và các biên nhận trước mốc dừng được bảo toàn.

| Điều kiện | Kết quả và chuyển trạng thái | Slot và phục hồi |
| --- | --- | --- |
| `continue` mới, đúng phiên bản, khi `stop_requested` | Lưu biên nhận `blocked` với `stop_in_progress`. Giữ `stop_requested` và phiên bản quan sát. `resume` cũng bị chặn ở trạng thái này. | Giữ chính sách slot đang áp dụng. Đọc lại trạng thái và gửi yêu cầu mới khi có mốc `paused` hợp lệ. |
| Chạm trần thời gian hoặc chi phí khi `stop_requested` và chưa có bằng chứng dừng an toàn | Chuyển `handed_off`, tăng phiên bản quan sát, kết thúc trạng thái điều khiển với `stop_state: null`. Giữ mã yêu cầu dừng, không cấp checkpoint. Ghi `time_limit` hoặc `cost_limit` và phần bằng chứng còn thiếu. | Giữ slot của phiên chưa xác minh. Gate tự nó không giữ slot. `dispatch` khi phục hồi và luồng có thẩm quyền của 003 chỉ được trả slot sau khi chứng minh phiên đã kết thúc hoặc chưa từng mở. Giữ kết quả bàn giao đã ghi và kiểm tra lại giới hạn trước mọi quyết định mở lại lượt. |

### Nhật ký công bố đầu ra

| Thực thể | Trường chính | Quy tắc |
| --- | --- | --- |
| Nhật ký công bố `DocumentPublication` | `run_id`, `step_id`, `operation_id`, `entries`, `outcome` | Gắn với công việc đã tạo đầu ra hoặc nhập spec. Ghi các mục theo thứ tự đường dẫn đích trước lần ghi đầu tiên. Mỗi mục chứa đường dẫn tương đối, danh tính và hash tệp trước khi ghi hoặc dấu đích trống, cùng danh tính tệp đã chuẩn bị, tham chiếu lưu bền vững và hash dự kiến. Kết quả là `pending`, `published` hoặc `handed_off`. Chỉ ghi `published` sau khi xác minh tất cả đích và lưu bền vững đầu ra. Khi bàn giao, ghi bằng chứng từng mục và đích bị chặn. |

Khi khởi động lại, runner so danh tính và hash của tệp thực tế với nhật ký dưới cùng ranh giới công bố. Hash trùng đơn lẻ chưa đủ để nhận tệp là đầu ra của lượt. Tệp trùng danh tính bản chuẩn bị và đúng hash được ghi nhận là đã công bố. Đích còn đúng trạng thái trước khi ghi và còn tệp chuẩn bị đã xác minh có thể được công bố tiếp. Mọi trường hợp khác phải bàn giao. Giữ các tệp đã công bố hợp lệ và chỉ mở gate khi cả nhóm đã đạt.

### Dữ liệu cũ và gián đoạn

- Kho mới dùng schema 2. Với kho schema 0/1, `migrate-state --legacy-writers-stopped` giữ khóa điều phối, xác minh điều kiện theo [hợp đồng 006](contracts/loop-management.md#nâng-cấp-kho-trạng-thái), rồi nâng cấp trong một giao dịch. Lỗi giao dịch giữ schema và dữ liệu cũ. Đọc lượt cũ bằng mã gốc. Trường chưa biết dùng `null` hoặc nhãn thiếu dữ liệu. Gắn lượt cũ chỉ khi runner đối chiếu được danh tính nguồn với mục được chọn.
- Khi khởi động lại, `dispatch` đọc trạng thái điều khiển trước khi chọn lượt đủ điều kiện. Với `stop_requested`, đối chiếu biên nhận và việc dở dang để hoàn tất dừng hoặc bàn giao. Với `paused`, duy trì mốc dừng tới khi có yêu cầu tiếp tục hợp lệ.
