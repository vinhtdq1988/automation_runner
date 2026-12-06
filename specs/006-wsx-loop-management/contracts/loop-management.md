# Hợp đồng quản lý vòng lặp wsx 006

CLI dùng `wsx --state-dir <state-dir>` trên host đã chọn, với JSON theo quy ước 003–005. Các lệnh mới kiểm tra ngữ cảnh kho và quyền theo chế độ `sample` hoặc `real`. Extension dùng danh sách đối số trực tiếp và ràng buộc phản hồi với host, workspace, kho trạng thái và lựa chọn hiện hành. Thời điểm trả về dùng ISO 8601 UTC.

## Danh mục và kế hoạch

| Lệnh | Đầu vào và kết quả |
| --- | --- |
| `catalog-list --workspace <path> --mode <mode> [--query <text>] [--run-state <state>] [--archived]` | Runner xác minh ngữ cảnh và trả `context_id`, spec, tác vụ, tình trạng liên kết và lượt khớp bộ lọc. Tìm theo tên hiển thị hoặc mã spec, tác vụ, lượt. Mỗi kết quả có ngữ cảnh phân biệt tên trùng. Ca chưa xác minh có trạng thái `unknown`. |
| `catalog-update --context <id> --input <json-file>` | JSON dùng `action`, `request_id` và trường đích tương ứng. Hành động gồm `add_spec`, `update_spec`, `add_task`, `update_task`, `archive`, `restore`, `link_run`. Khi sửa mục đã có, gửi mã mục và `expected_revision`. Trả mục đã lưu hoặc mã lỗi cùng phiên bản hay mã lượt đang chặn. `link_run` yêu cầu mã lượt gốc và ngữ cảnh khớp. |
| `execution-plan --context <id> --spec <id> --task <id>` | Tìm hoặc tạo kế hoạch theo cặp spec, tác vụ và dấu đầu vào. Trả đối tượng kế hoạch theo cấu trúc bên dưới. |
| `execution-plan --context <id> --plan <id>` | Đọc bản đã lưu và trạng thái sẵn sàng hiện hành. Với bản lỗi thời, trả lý do hoặc phần dữ liệu bị thay đổi. |
| `confirm-plan --context <id> --plan <id> --digest <sha256> --request-id <uuid>` | Đối chiếu dấu đầu vào và điều kiện chặn. Trả đối tượng kế hoạch với `confirmed_at` đã ghi hoặc lỗi `plan_outdated`, `destination_conflict`, `source_unverified`. |
| `enqueue --context <id> --plan <id> --request-id <uuid>` | Dùng kế hoạch đã xác nhận. Runner kiểm tra lại nguồn, đích, quyền, trạng thái liên kết và digest trước khi lưu yêu cầu cùng liên kết lượt. Trả `schema_version: 2`, `context_id`, `run_id`, `state_dir`, `plan_id`, `state: accepted`. Khi thiếu slot, `progress` trả lý do chờ. |

Các thao tác ghi dùng khóa yêu cầu theo kho. Gửi lại đúng mã với cùng tham số trả biên nhận đã lưu và cho đọc trạng thái hiện hành. Dùng cùng mã với đầu vào khác trả `request_id_conflict`. **Chạy** từ bảng dùng duy nhất kế hoạch đã xác nhận cho spec, tác vụ và ngữ cảnh đã chọn.

### Dữ liệu ghi danh mục và phản hồi kế hoạch

Mọi đầu vào `catalog-update` chứa `action` và `request_id` (UUID). Bảng dưới ghi toàn bộ trường bổ sung được chấp nhận. Mã và tên là chuỗi không rỗng. `expected_revision` là số nguyên không âm. Đường dẫn tương đối theo repo. `source_kind` nhận `existing` hoặc `planned`.

| `action` | Trường bắt buộc | Trường tùy chọn |
| --- | --- | --- |
| `add_spec` | `display_name`, `source_kind`, `source_path` | — |
| `update_spec` | `spec_id`, `expected_revision` | Ít nhất một trong `display_name`, `source_kind`, `source_path`. Runner kiểm tra lại cặp loại và đường dẫn sau khi áp dụng thay đổi. |
| `add_task` | `spec_id`, `display_name`, `task_path` | — |
| `update_task` | `task_ref_id`, `expected_revision` | Ít nhất một trong `display_name`, `task_path`. |
| `archive`, `restore` | Một trong `spec_id` hoặc `task_ref_id`, cùng `expected_revision` | — |
| `link_run` | `spec_id`, `run_id`, `expected_revision` của spec | `task_ref_id` khi xác minh được. Runner kiểm tra mục tác vụ thuộc spec và khớp đầu vào gốc. |

Đầu vào mẫu để đổi tên spec.

```json
{"action":"update_spec","request_id":"30e35bd3-100d-41d6-b5bb-ff4bfcbe1cbc","spec_id":"spec-01","expected_revision":3,"display_name":"Quản lý vòng lặp"}
```

`catalog-update` thành công trả `schema_version: 2`, `request_id`, `context_id`, `entity_kind` (`spec`, `task` hoặc `run_link`) và `entity` chứa các trường của thực thể tương ứng trong [mô hình dữ liệu](../data-model.md). `link_run` tăng phiên bản spec khi tạo liên kết mới và trả thêm `spec_revision`. Khi bỏ qua `task_ref_id`, runner giữ liên kết ở cấp spec, với `task_ref_id: null`.

`catalog-list` trả `schema_version: 2`, `context_id` và `items`. Mỗi phần tử có `spec`, `tasks`, `run_links` theo mô hình dữ liệu, `source_status` (`verified`, `planned`, `missing`, `access_denied` hoặc `unknown`) và `matched_run_ids` chứa các mã khớp bộ lọc. Mỗi mục tác vụ có thêm `link_status` theo cùng tập trạng thái, trừ `planned`. Mỗi lượt có thêm `state` theo `progress` v2, dùng `unknown` khi chưa xác minh được. Các danh sách rỗng dùng `[]`.

`execution-plan` và `confirm-plan` trả cùng đối tượng cấp cao với các trường sau.

| Trường | Kiểu và quy ước |
| --- | --- |
| `schema_version`, `context_id` | Số `2` và mã ngữ cảnh. |
| `plan_id`, `spec_id`, `task_ref_id`, `input_digest` | Các mã là chuỗi. Dấu đầu vào là SHA-256 dạng hex. Cặp `plan_id` và `input_digest` định danh bản xác nhận. |
| `created_at`, `confirmed_at`, `state` | Thời điểm UTC. `confirmed_at: null` trước khi xác nhận. `state` là `draft`, `confirmed` hoặc `outdated`, kể cả khi bản lỗi thời còn giữ thời điểm xác nhận cũ. |
| `ready_to_run`, `blockers` | Boolean và danh sách `{code, detail, path}`. `path` là đường dẫn tương đối hoặc `null`. `ready_to_run` chỉ đúng nếu bản đã xác nhận và đủ điều kiện tiếp nhận. Slot được xét khi điều phối. |
| `source`, `destination` | `source` có `{kind, path, commit, sha256}`. Hai trường cuối là `null` nếu chưa có nguồn đã xác minh. `destination` có `feature_dir` và `paths`, đều dùng đường dẫn tương đối. |
| `steps`, `limits` | Mỗi bước có `{step_id, outputs, gate, approval_required, branches}`. `gate` là `{id, version, criteria}` hoặc `null`. `criteria` là danh sách chuỗi. `branches` là danh sách `{condition, decision, next_step_id}`, dùng `null` ở đích kết thúc hoặc bàn giao. `limits` có `max_retries`, `max_active_seconds`, `max_cost_microunits` và `currency` theo cấu hình 003. |

Ví dụ phần trạng thái trong phản hồi `confirm-plan` sau khi xác nhận thành công.

```json
{
  "schema_version": 2,
  "context_id": "context-01",
  "plan_id": "plan-01",
  "spec_id": "spec-01",
  "task_ref_id": "task-01",
  "input_digest": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "created_at": "2026-12-06T08:00:00Z",
  "confirmed_at": "2026-12-06T08:05:00Z",
  "state": "confirmed",
  "ready_to_run": true,
  "blockers": []
}
```

Các lệnh danh mục, kế hoạch và tiếp nhận 006 trả mã thoát `0` khi thành công. Với đầu vào sai hoặc thao tác bị chặn, trả mã `2` và `{error, detail}`. `error` là mã ổn định cho extension, `detail` là thông báo. Trả thêm `current_revision` khi mục đã đổi, `blocking_run_ids` khi lưu trữ bị chặn, hoặc `path` khi đích xung đột. Giữ biên nhận ghi đã xác nhận để phát lại đúng kết quả.

Nguồn spec có sẵn được nhận diện bằng commit, đường dẫn tương đối và hash nội dung. Đích tài liệu thuộc `task.feature_dir` trong worktree của lượt. Hiển thị các đầu ra tài liệu do adapter khai báo, gồm `spec.md`, nhóm kế hoạch và `tasks.md`. Kiểm tra quyền và xung đột khi lập hoặc xác nhận kế hoạch, tiếp nhận lượt, chuẩn bị phiên và trước khi công bố đầu ra. Tệp nguồn tại đúng đích có thể dùng khi nội dung khớp bản đã chốt. Các lần sửa hợp lệ do chính lượt tạo phải có bằng chứng sở hữu đầu ra và mốc nội dung. Nếu có xung đột bên ngoài phạm vi này, báo `destination_conflict`, nêu đích bị chặn và yêu cầu chọn cấu hình với đích mới. Quy tắc này áp dụng cho đầu ra tài liệu. Bước `implement` sửa mã trong phạm vi quyền 003.

Spec có sẵn dùng tệp thường tại commit đã chốt. Runner từ chối symlink và submodule. Với vị trí dự kiến, `source_path` phải khớp đích `task.feature_dir/spec.md`. Bản xem trước trả điều kiện chặn nếu hai vị trí lệch nhau.

### Công bố đầu ra tài liệu

Runner chuẩn bị tệp và lưu ý định công bố theo [mô hình dữ liệu](../data-model.md#nhật-ký-công-bố-đầu-ra). Khi ghi tệp mới, dùng thao tác nguyên tử có điều kiện đích chưa tồn tại. Với bản sửa có bằng chứng thuộc đúng lượt, runner chỉ thay tệp khi worktree chính có quyền ghi dành riêng cho runner trong lúc công bố. Agent làm việc trên bản cách ly. Mọi đường ghi do runner quản lý phải dùng cùng khóa công bố theo lượt. Dưới khóa, kiểm tra đường dẫn, danh tính và hash bản trước ngay tại ranh giới thay tệp nguyên tử. Nếu hồ sơ host chưa chứng minh được quyền ghi riêng, chặn công bố bản sửa và bàn giao.

Sau gián đoạn, runner đối chiếu từng mục với ý định, danh tính tệp và hash. Chỉ tiếp tục những mục đã xác minh là chưa ghi và còn đủ điều kiện. Tệp đã ghi hợp lệ được giữ nguyên. Nếu còn tệp xung đột hoặc thiếu bằng chứng, giữ phần đã công bố và bằng chứng, rồi bàn giao. Xung đột có lý do `destination_conflict` và đường dẫn đích. Chỉ ghi biên nhận công bố thành công, mở gate hoặc mở đích duyệt sau khi xác minh đủ nhóm. Trường hợp nguồn trùng đúng đích chỉ đọc bản đã chốt để nhập spec. Khi có yêu cầu dừng, đối chiếu thao tác ghi đang diễn ra trước khi cấp mốc dừng. Nếu mốc giữ một nhóm công bố dở dang đã xác minh, ghi tham chiếu công bố vào checkpoint để tiếp tục cùng lượt. Trong lúc yêu cầu dừng có hiệu lực, giữ gate và đích duyệt ở trạng thái chưa mở.

## Điều khiển và phiên bản trạng thái

```text
wsx --state-dir <state-dir> stop --context <id> --run <run-id> --request-id <uuid> --expected-revision <n>
wsx --state-dir <state-dir> continue --context <id> --run <run-id> --request-id <uuid> --expected-revision <n>
wsx --state-dir <state-dir> progress --run <run-id> --format-version 2
```

- Kết quả điều khiển trả mã thoát `0` với `schema_version: 2`, `context_id`, `run_id`, `request_id`, `request_outcome`, `observation_revision`, `state` và `reason` (mã lý do hoặc `null`). `request_outcome` là `accepted`, `already_terminal`, `stale_revision` hoặc `blocked`. Lỗi đầu vào, không có quyền, sai ngữ cảnh và xung đột mã dùng mã thoát `2` với `{error, detail}`. Giữ kết quả gốc trong giao dịch. Phản hồi phát lại thêm `current_observation` với `state` và `observation_revision` hiện hành. Nếu chưa đọc được quan sát hiện hành, dùng `null` và bảng phải làm mới `progress` trước khi bật điều khiển.
- Phát lại yêu cầu sau mất phản hồi giữ nguyên toàn bộ tải tin gốc, gồm `expected_revision`. Một thao tác mới dùng mã mới và bản quan sát hiện hành. Với lượt cũ chưa xác minh ngữ cảnh, bản đọc v2 giữ mã lượt và báo `context_id: null`. Chỉ bật điều khiển khi runner xác minh ngữ cảnh và quyền của lượt.
- `stop_requested` và `paused` hiển thị lần lượt **Đang dừng** và **Đã dừng**. `progress` là nguồn xác nhận mốc dừng và hành động tiếp theo. `continue` trả chờ khi còn điều kiện duyệt hoặc hết slot. Xử lý phần bằng chứng còn thiếu qua `resume-evidence` của 003. Lệnh `resume` hiện hành phải tuân trạng thái điều khiển và luồng xác minh của lượt.
- Khi phiên bản còn hiệu lực và lượt đang `stop_requested`, `continue` trả `blocked` với `reason: stop_in_progress`, giữ nguyên trạng thái, phiên bản quan sát và slot. Lần thử sau cần đọc lại `progress` và dùng `request_id` mới. Nếu phiên bản gửi lên đã cũ, áp dụng `stale_revision` trước khi xét trạng thái. Khi chạm trần trong lúc chưa chứng minh được dừng an toàn, `progress` trả `handed_off` với lý do `time_limit` hoặc `cost_limit` của 003, `pause_checkpoint: null` và thông tin bằng chứng còn thiếu. Giữ slot của phiên chưa xác minh. `resume-evidence` có thể bổ sung bằng chứng phục vụ đối chiếu. Việc mở lại lượt vẫn phải qua kiểm tra quyền và ngân sách theo 003.
- Tiếp nhận dừng được tuần tự hóa với ranh giới khởi chạy thực tế của supervisor và các giao dịch chuyển bước, mở gate, áp dụng quyết định duyệt. Monitor dùng cùng rào ngắn theo lượt với giao dịch tiếp nhận dừng, kiểm tra cờ trước khi mở phiên thật và ghi nhận việc mở. Cấp trước slot hoặc sinh tiến trình monitor chỉ là ý định. Nếu đã bắt đầu khởi chạy mà chưa biết kết quả, runner phải đối chiếu biên nhận trước khi xác nhận dừng an toàn. Giữ rào ngắn riêng với khóa toàn vòng đời của worker để tiếp nhận dừng ngay khi worker đang bận.

### Phản hồi tiến trình và tương thích 005

`progress --format-version 2` trả mã thoát `0` với các trường của 005, `schema_version: 2` và các trường dưới đây. `state` phản ánh trạng thái runner đã xác nhận, gồm `stop_requested` và `paused` khi áp dụng. `allowed_actions` bổ sung `stop` và `continue` khi runner xác nhận đủ quyền và điều kiện tương ứng. `stop_requested` giữ danh sách này rỗng. Lượt không tồn tại và đầu vào sai trả mã `2` với `{error, detail}`.

| Trường | Kiểu và quy ước |
| --- | --- |
| `context_id`, `plan_id` | Mã chuỗi hoặc `null` khi chưa xác minh ngữ cảnh hoặc lượt cũ không có kế hoạch. |
| `control` | Đối tượng `{stop_state, stop_request_id, reason, next_action}`. `stop_state` là `stop_requested`, `paused` hoặc `null`. `stop_request_id` là UUID hoặc `null`. `reason` là mã lý do hoặc `null`. `next_action` là `wait`, `continue`, `review`, `resume_evidence` hoặc `null`. Trường này hướng dẫn bước kế tiếp, quyền thao tác lấy từ `allowed_actions`. |
| `pause_checkpoint` | Đối tượng có đủ trường `PauseCheckpoint` trong mô hình dữ liệu hoặc `null`. `source_step_id` là chuỗi hoặc `null`. `operation_refs`, `review_refs`, `evidence_ids` là danh sách mã. `usage` có `retries_used`, `active_seconds_used`, `cost_microunits_used` và `currency`. `active_time_boundary` là thời điểm UTC đóng đoạn tính giờ hoặc `null` nếu chưa từng bắt đầu tính giờ. |
| `history_completeness`, `decision_events` | `history_completeness` là `complete`, `partial` hoặc `unknown`. `decision_events` là danh sách `DecisionEvent` theo thứ tự đã lưu. Hai trường mã lần thử và lần gate đều có mặt, dùng `null` ở trường không áp dụng. `result` là mã kết quả, hoặc `null` khi quyết định không có kết quả gate. `reason` là chuỗi giải thích, `evidence_ids` là danh sách mã. |

Phần mở rộng v2 dưới đây minh họa lượt đã dừng trước khi cấp phiên.

```json
{
  "schema_version": 2,
  "context_id": "context-01",
  "plan_id": "plan-01",
  "state": "paused",
  "observation_revision": 5,
  "allowed_actions": ["continue"],
  "control": {"stop_state":"paused","stop_request_id":"30e35bd3-100d-41d6-b5bb-ff4bfcbe1cbc","reason":null,"next_action":"continue"},
  "pause_checkpoint": {
    "run_id":"luot-01","checkpoint_version":1,"step_id":"specify","source_step_id":null,
    "operation_refs":[],"review_refs":[],"evidence_ids":[],
    "usage":{"retries_used":0,"active_seconds_used":0,"cost_microunits_used":0,"currency":"USD"},
    "active_time_boundary":null
  },
  "history_completeness":"complete",
  "decision_events":[]
}
```

`enqueue --task <task-json> --request-id <uuid>` giữ mã thoát và phản hồi 005. Khi thành công trả `schema_version: 1`, `run_id`, `display_name`, `state_dir` và `state: accepted`. `progress --run <run-id>` giữ phản hồi v1 và mã thoát 005. Với `stop_requested` hoặc `paused`, bản v1 trả `state: unknown`, `allowed_actions: []` và `target: null`. Bản v2 dùng trường `control` để hiển thị đúng trạng thái. Giữ tương thích lệnh đọc với kho trước khi nâng cấp.

### Nâng cấp kho trạng thái

```text
wsx --state-dir <state-dir> migrate-state --legacy-writers-stopped
```

Kho mới khởi tạo thẳng ở schema SQLite 2. Kho đã có schema 0 hoặc 1 nâng cấp qua lệnh trên. Dừng `dispatch`, worker ghi kho và CLI cũ trước khi xác nhận cờ. Lệnh lấy khóa điều phối, kiểm tra tiến trình ghi và phiên cũ theo bằng chứng hiện có, đối chiếu worker và slot theo 005. Nếu thiếu cờ, còn tiến trình ghi hoặc chưa đối chiếu được trạng thái cần thiết, trả mã `2` với mã tương ứng `legacy_writers_not_confirmed`, `state_busy` hoặc `migration_reconciliation_required` và giữ nguyên schema. Các lệnh ghi khác của CLI 006, kể cả `dispatch` và `configure-scheduler`, trả `migration_required` trên kho cũ. Phản hồi v1 được bảo toàn khi đọc kho cũ và khi dùng đường lệnh cũ trên kho đã nâng cấp.

Sau khi đủ điều kiện, chuyển schema và bảo toàn dữ liệu trong một giao dịch. Thành công trả mã `0` với `{schema_version: 2, state_dir, previous_store_schema_version, store_schema_version: 2}`. Trên kho schema 2, lệnh trả thành công với cả hai trường phiên bản kho bằng `2`, không chạy lại chuyển đổi. Nếu giao dịch thất bại, trả `migration_failed`, giữ dữ liệu và phiên bản cũ, xử lý nguyên nhân rồi chạy lại khi điều kiện vẫn thỏa. Tiến trình cũ tiếp tục được giữ ở trạng thái dừng khi mở kho schema 2.

Lệnh `evidence --context <id> --run <run-id> --gate <gate-execution-id> --evidence <evidence-id>` đọc phần được phép hiển thị sau khi runner kiểm tra quan hệ, loại, hash và giới hạn kích thước. Nếu chưa có gate, dùng `--attempt <attempt-id>` để đọc bằng chứng gắn với lần thử. Trả thông báo rõ khi thiếu dữ liệu hoặc quyền. Lệnh `review-snapshot`, `request` và `submit` dùng quy tắc ràng buộc phiên bản của 005. Bản kế hoạch phát triển đang có hiệu lực mở qua đích hiện hành. Bản hết hiệu lực mở ở chế độ lịch sử nếu còn snapshot.

## Bảng wsx

- **Cài đặt** dùng thiết lập ban đầu, kiểm tra, chẩn đoán kết nối và đổi cấu hình chủ động. Lưu kết nối trong `workspaceState` của VS Code, kiểm tra host và thư mục workspace trước khi dùng lại. Khi cấu hình đã lưu còn đúng ngữ cảnh, lệnh thiết lập chỉ mở khung **Cài đặt**. Lệnh **Đổi thiết lập wsx** mở trình cấu hình, lưu sau khi xác minh thành công và giữ cấu hình trước đó nếu người dùng hủy.
- **Vận hành** chứa danh mục, bản xem trước, gửi chạy, điều khiển và chi tiết lượt. Trạng thái điều phối cho thao tác gửi chạy lấy từ kết nối đang dùng. Chi tiết lượt đọc từ kho của lượt được chọn.
- **Lịch sử vận hành** luôn hiển thị danh sách lượt đã mở trong ngữ cảnh workspace và host hợp lệ, kể cả khi **Vận hành** có lượt đang được chọn. Mỗi mục chỉ rõ mã lượt và kho đã lưu. **Mở lượt theo mã** tra trong kho trạng thái của kết nối đang dùng. Sau khi xác minh đích mở, bảng chuyển sang chi tiết lượt trong **Vận hành**. Dữ liệu lịch sử và bằng chứng dùng thông tin runner xác nhận theo quyền hiện hành.
- Cây dẫn từ spec → tác vụ → lượt → bước → lần thử hoặc lần kiểm tra. Bản xem trước ghi thứ tự dự kiến, điều kiện, bằng chứng dự kiến, các điểm duyệt và giới hạn. Sơ đồ tiến trình hiển thị riêng nhánh đã diễn ra qua nhãn chữ, gồm vòng thử lại cùng bước và lý do kết thúc. Có thể đến chi tiết gate, phản hồi và quyết định bằng bàn phím.
- **Dừng** và **Tiếp tục** luôn ghi mã lượt được chọn, dùng phiên bản quan sát mới nhất từ runner. Chặn điều khiển khi đích chưa xác minh, dữ liệu cũ hoặc workspace chưa được tin cậy. Sau kết nối lại, đọc đúng lượt, lấy thời điểm xác nhận gần nhất, đối chiếu yêu cầu còn chờ và bỏ phản hồi cũ hơn hoặc thuộc lựa chọn khác.
- Khi CLI chưa hỗ trợ 006, giữ mở lượt và theo dõi theo năng lực 003–005. Bảng hiển thị yêu cầu nâng cấp ở thao tác cần 006. Workspace hạn chế tiếp tục theo cơ chế cấp quyền hiện có.
