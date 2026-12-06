# Hợp đồng điều hướng workflow wsx 005

Các lệnh dùng `wsx --state-dir <state-dir>`. CLI xử lý JSON như 003/004. Extension truyền đối số trực tiếp tới chương trình wsx trên host đã chọn. Thư mục trạng thái và đường dẫn do CLI trả dùng quy tắc chuẩn hóa của host.

## Tiếp nhận và điều phối

| Lệnh | Kết quả |
| --- | --- |
| `configure-scheduler --max-sessions <n> --worktree-root <absolute-path>` | Cấu hình cấp kho do người vận hành chạy trên host. Kiểm tra phạm vi thư mục và `n` dương. Trả `schema_version`, `state_dir`, `max_sessions` và `worktree_root`. Nếu số slot đang giữ lớn hơn `n`, trả mã thoát `2` với `error: max_sessions_below_reserved` và giữ cấu hình hiện hành. Chỉ dùng cấu hình do tài khoản runner quản lý. |
| `dispatch` | Chạy tiến trình điều phối lâu dài trên host. Mỗi kho có một tiến trình giữ khóa điều phối. Lần chạy mới đối chiếu ý định, slot và công việc đang chờ trước khi mở phiên mới và trước khi phát tín hiệu sẵn sàng. Dùng cơ chế quản lý tiến trình của host khi cần tự khởi động lại. |
| `scheduler-status` | Đọc kho đã cấu hình và trả `schema_version: 1`, `state_dir` và `dispatch_ready`. Giá trị `true` yêu cầu tín hiệu `dispatch` có tuổi từ 0 đến 5 giây theo đồng hồ host. Tín hiệu vắng mặt, quá hạn hoặc nằm trong tương lai cho giá trị `false`. Lỗi đọc hoặc kho chưa cấu hình trả mã thoát `2` với `error`. |
| `enqueue --task <task-json> --request-id <uuid>` | Kiểm tra tác vụ và quyền rồi lưu yêu cầu trước khi trả mã thoát `0` cùng một đối tượng `schema_version: 1`, `run_id`, `display_name`, `state_dir`, `state: accepted`. `accepted` xác nhận đã lưu. Đọc `progress` để biết trạng thái mới nhất. |

- Mã lượt dùng chữ thường ASCII, chữ số, dấu gạch ngang và hậu tố số tối thiểu hai chữ số. Runner chuẩn hóa dấu tiếng Việt, gộp dấu gạch và giới hạn phần tên ở 48 ký tự, dùng `luot` khi phần tên rỗng. Ví dụ `cap-nhat-bao-cao-02`. Ràng buộc duy nhất của SQLite bao gồm cả mã lượt cũ. Mã của lượt 005 không đổi khi dùng lại cùng yêu cầu.
- Hai cửa sổ tạo hai `request_id` riêng. Một cửa sổ lưu mã đã gửi trong khi chờ xác nhận, dùng lại mã đó nếu bị mất phản hồi và đưa lượt vào danh sách gần đây sau khi runner xác nhận đã lưu. Cùng mã yêu cầu và cùng đầu vào trả kết quả tiếp nhận đã lưu. Cùng mã với đầu vào khác trả lỗi mã thoát `2`.
- Khi thiếu slot, `progress` phản ánh `waiting_for_slot` và lý do `max_sessions` ở mức lượt hoặc bước phù hợp. Gate và chờ duyệt không giữ slot. Worker chờ duyệt hoặc gate không bị tính vào giới hạn số phiên AI. Cập nhật trần và cấp slot phải tuần tự hóa theo giao dịch của kho. Worker chờ slot sau khi kích hoạt kiểm tra lại tại cùng bước trong giới hạn của lượt. Sau gián đoạn, điều phối phục hồi cùng lượt và bước theo dữ kiện đã đối chiếu.
- Với worktree được cấp tự động ở chế độ thật, pilot v2 có `schema_version: 2`, `decision: approve-pilot`, `owner`, `task_sha256`, `profile_sha256`, `workflow_sha256`, `base_commit` và `worktree_policy`. Chính sách ghi `kind: detached-per-run`, `root` và `allow_repeated_runs: true`. Chữ ký dùng namespace `wsx-pilot`. Hash tác vụ là hash cấu hình nguồn chuẩn hóa. Đặt quyết định tại `pilot-approvals/<task_sha256>.json` trong kho trạng thái cùng tệp chữ ký `.json.sig`. Lượt nhận qua CLI v1 tiếp tục dùng `pilot-approval.json`. Runner lưu riêng hash hiệu lực và dấu vết pilot cho từng lượt. Quyền được kiểm tra tại lúc nhận, cấp worktree và lúc mở hoặc phục hồi phiên. Kiểm tra hoặc thao tác Git dùng cấu hình runner tin cậy và vô hiệu hóa hook khi tạo worktree.
- CLI 003/004 giữ đầu ra và mã thoát cho `start`, `status`, `resume`, `request`, `submit` và `review-snapshot`. Trên kho đã bật điều phối, mọi lần mở phiên của CLI mới phải dùng chung slot. `resume` trên lượt do điều phối quản lý dùng cùng danh tính, khóa lượt, cấu hình hiệu lực đã lưu và cơ chế kiểm tra pilot v2. Kho chuyển đổi phải kết thúc hoặc đối chiếu phiên cũ và dừng tiến trình ghi từ CLI cũ trước khi bật cơ chế slot.

## Đọc tiến trình và lịch sử duyệt

Lệnh `progress --run <run-id>` trả mã thoát `0` với một đối tượng phiên bản 1. Lượt không tồn tại và đầu vào sai trả mã `2` với `error`. Một phản hồi thành công có các trường cấp cao sau.

| Trường | Kiểu và quy ước |
| --- | --- |
| `schema_version`, `observation_revision` | Số nguyên bằng 1 cho schema, số nguyên không âm tăng theo từng lượt cho phiên bản quan sát. |
| `run_id`, `state_dir`, `display_name`, `mode`, `created_at`, `worktree` | Mã và dữ liệu nhận diện. Chế độ là `sample` hoặc `real`. Dùng `null` cho dữ kiện không xác minh được. Thời điểm dùng ISO 8601 UTC. |
| `state`, `waiting_reason`, `current_step_id`, `source_step_id` | Trạng thái lượt, lý do chờ và mã bước hiện hành. `source_step_id` chỉ bước sinh đầu ra khi đang kiểm tra bản sửa. Trường tùy ngữ cảnh dùng `null`. |
| `stages` | Danh sách `{stage_id, steps}` theo thứ tự của workflow. Một bước có `step_id`, `state`, `attempts`, `reviews`. Thứ tự và quan hệ theo [mô hình dữ liệu](../data-model.md). |
| `target`, `handoff`, `allowed_actions` | Đích hiện hành gồm `step_id`, `target_id`, `version_digest` và `actions`, hoặc `null`. Bàn giao hiện hành gồm lý do, giải thích và thông tin hoặc tham chiếu còn thiếu, hoặc `null`. `allowed_actions` là danh sách thao tác cấp lượt đã được runner xác nhận, gồm `resume` khi có thể tiếp tục và `resume_evidence` khi có thể nộp chứng cứ phục hồi. |

Mục lần thử có `attempt_id`, `ordinal`, `state`, `retry_reason`, `is_current` và `checks`. Mục lần kiểm tra có `gate_execution_id`, `source_step_id`, `review_step_id`, `input_kind`, `conclusion` và `evidence_ids`. Kết luận là `pass`, `fail`, `unverified` hoặc `null` khi chưa có kết quả. Mục bản duyệt có `target_id`, `version_digest`, `ordinal`, `gate_execution_id`, `validity`, `can_open_snapshot` và `decision`. Hiệu lực là `current`, `approved`, `rejected`, `superseded` hoặc `unknown`. Bảng dùng thứ tự lịch sử để đặt nhãn **Bản duyệt 1**, **Bản sửa 1** và các bản sau khi có căn cứ. Thiếu lịch sử dùng danh sách rỗng cùng trạng thái chưa xác định ở nơi cần thiết.

| Mã trạng thái | Nhãn |
| --- | --- |
| `not_started` | Chưa chạy |
| `waiting_for_slot`, `launch_pending` | Chờ khởi chạy |
| `running` | Đang chạy |
| `gate_pending` | Đang kiểm tra |
| `awaiting_review` | Chờ duyệt |
| `decision_pending` | Chờ áp dụng quyết định |
| `completed` | Đã hoàn thành |
| `rejected` | Bị từ chối |
| `handed_off` | Đã bàn giao |
| `unknown` | Chưa xác định |

- `review-snapshot --run <id> --target <target-id> --version <digest> --historical [--path <path>]` chỉ đọc bản lịch sử có trong sự kiện duyệt của lượt. CLI tra snapshot đã ghi, đối chiếu hash và giới hạn đọc như 004. Giao diện đánh dấu bản lịch sử và chỉ cho phép xem. Lệnh mặc định vẫn xác minh đích hiện hành.
- `request` hỗ trợ thêm cặp tùy chọn `--target <target-id> --version <digest>` cho thao tác duyệt. Khi truyền, CLI phải đối chiếu cặp đã xem với đích khi xuất. Đích thay đổi yêu cầu tải lại. `submit` tiếp tục dùng chữ ký ràng buộc lượt, đích, phiên bản và yêu cầu. Extension trước khi nộp phải kiểm tra yêu cầu thuộc lượt đang chọn và xác minh đích hiện hành.
- Với CLI cũ, extension dùng `status` cho theo dõi, mở theo mã và hướng dẫn duyệt theo năng lực đã kiểm tra. Thiếu hỗ trợ `enqueue` cần hiển thị cách nâng cấp để chạy qua hàng chờ. Lỗi đọc của CLI có hỗ trợ `progress` giữ nguyên cảnh báo dữ liệu cũ.

## Bảng wsx trong VS Code

| Ngữ cảnh | Hành động ưu tiên |
| --- | --- |
| Workspace hạn chế hoặc thiếu cấu hình | Cấp quyền, thiết lập, kiểm tra lại hoặc mở hướng dẫn theo lý do. |
| Sẵn sàng | Chạy theo chế độ đã chọn hoặc mở lượt gần đây hay nhập mã. Sau xác nhận tiếp nhận, tự mở tiến trình lượt vừa tạo. Thiết lập mẫu cho phép chọn fixture đã có để hai cửa sổ có thể chạy vào cùng kho trạng thái. |
| Kho đã cấu hình, chưa xác nhận điều phối sẵn sàng | Cho gửi yêu cầu và mở lượt. Hiển thị điều phối chưa sẵn sàng khi `dispatch_ready` là `false`, hướng dẫn kiểm tra hoặc khởi động `dispatch` trên host. Lượt đã tiếp nhận mở bằng mã đã lưu. Khi còn chờ mở phiên, bảng hiển thị thông tin điều phối cùng lý do chờ slot nếu có. |
| Đang chờ, chạy hoặc kiểm tra | Mở và làm nổi bật bước hiện hành. Khi chờ slot, hiển thị lý do và giữ liên kết cùng mã. |
| Chờ duyệt hoặc chờ áp dụng | Đưa đến bản hiện hành. Hiển thị thao tác được runner cho phép và hướng dẫn CLI theo phiên bản. Khi chờ áp dụng, trình bày trạng thái tiếp nhận. |
| Có thể tiếp tục hoặc bàn giao | Đưa đến lý do, bằng chứng và quyết định cần bổ sung. Chỉ mở tiếp tục khi runner xác nhận đủ điều kiện. |
| Kết thúc | Đưa đến kết quả và cho phép quay về danh sách lượt. |

Cây hiển thị **Lượt → Giai đoạn → Bước → Lịch sử của bước**. Người dùng đến được bản hiện hành hoặc chi tiết bàn giao trong tối đa hai thao tác từ lượt đã chọn. Ưu tiên tên và số lần thử, dùng mã hoặc ngữ cảnh để phân biệt. Mã gốc có thao tác sao chép trong chi tiết. Khi đọc thất bại, đánh dấu dữ liệu cũ, hiển thị giờ đọc thành công gần nhất nếu có, vô hiệu hóa thao tác cần đích hiện hành và cho làm mới. Phản hồi chỉ cập nhật bảng nếu thuộc đúng lựa chọn và có phiên bản từ mức đang hiển thị trở lên.

Kiểm tra `scheduler-status` khi thiết lập, khi đổi ngữ cảnh kho và cùng nhịp làm mới bảng. Phản hồi chỉ cập nhật ngữ cảnh kho đã gửi. Lỗi đọc hiển thị tình trạng điều phối chưa xác định và giữ cảnh báo kết nối. US1 nghiệm thu hành động theo trạng thái cấp lượt, bước hiện hành, đích duyệt và chi tiết bàn giao bằng thông tin cấp lượt. US2 nghiệm thu cây và trạng thái của từng bước theo hợp đồng đầy đủ.
