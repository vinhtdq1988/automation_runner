# Nghiệm thu runner wsx tuần tự

Các lệnh dưới đây dành cho bản triển khai của tính năng 003. Fixture dùng repo Git tạm có commit cơ sở, bộ giám sát mô phỏng, khóa phê duyệt thử nghiệm và dữ liệu chi phí giả lập. [Hợp đồng CLI](contracts/cli.md) · [Hợp đồng adapter](contracts/runner-adapter.md)

## Chuẩn bị

Cần Python 3.12, Git và OpenSSH có `ssh-keygen -Y`. Chạy từ gốc repo trên Windows hoặc Linux. Các lệnh sau dùng Python trực tiếp từ môi trường ảo.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest -q tests
```

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q tests
```

Để theo dõi một lượt mẫu trên Linux, dùng môi trường ảo vừa tạo. Fixture xuất cấu hình tin cậy, tệp tác vụ, khóa riêng thử nghiệm và thư mục trạng thái nằm ngoài worktree của fixture.

```bash
. .venv/bin/activate
python -m tests.fixtures.wsx_demo --root .wsx-demo --scenario happy-path
wsx --state-dir .wsx-demo/state start --task .wsx-demo/task.json --run-id demo
```

Trong terminal thứ hai, chạy các lệnh dưới đây khi `status` báo `awaiting_review` ở `review-spec`. Lặp lại ở `review-plan` với tên tệp yêu cầu khác.

```bash
. .venv/bin/activate
wsx --state-dir .wsx-demo/state status --run demo
wsx --state-dir .wsx-demo/state request --run demo --action approve --out .wsx-demo/review-spec.json
ssh-keygen -Y sign -f .wsx-demo/owner_key -n wsx-control .wsx-demo/review-spec.json
wsx --state-dir .wsx-demo/state submit --request .wsx-demo/review-spec.json --signature .wsx-demo/review-spec.json.sig
```

Lượt kết thúc với mã thoát `0`. Trạng thái có đúng thứ tự sáu bước, bốn lần thử AI, bốn gate đạt gắn với đúng snapshot và hai quyết định đã áp dụng. Ghi nhận runner tự thu tín hiệu kết thúc mỗi phiên. Các lệnh `status` ở trên phục vụ kiểm tra điểm duyệt.

## Ma trận kiểm tra

Dùng trình chạy kiểm thử trong môi trường ảo đã chuẩn bị. Các nhóm file sau là điểm nghiệm thu cần có khi triển khai.

| Tiêu chí | Lệnh sau khi kích hoạt môi trường ảo | Kết quả cần quan sát |
| --- | --- | --- |
| SC-001, SC-005 | `python -m pytest -q tests/integration/test_workflow.py` | Luồng đạt có 6 bước, 4 phiên và 4 gate, 2 lần chờ duyệt. Tự thu kết quả phiên. Truy từ gate và quyết định đến đầu ra, từ bàn giao mẫu đến người nhận và bằng chứng còn thiếu. |
| SC-002 | `python -m pytest -q tests/integration/test_limits_and_retry.py` | Chạy đủ 13 ca ở danh sách dưới đây. Ghi đúng căn cứ và trường bàn giao áp dụng. |
| SC-003 | `python -m pytest -q tests/integration/test_recovery.py` | Dùng lại gate đã lưu, nối job còn chạy, chạy lại gate an toàn và bàn giao khi thiếu bằng chứng. Kiểm tra hai yêu cầu tiếp tục đồng thời, biên gián đoạn trước/sau lời gọi mở phiên và gate, thời gian tạm dừng và chi phí vẫn tích lũy. Với bàn giao thiếu bằng chứng, chỉ yêu cầu đủ căn cứ của đúng người phụ trách được tiếp tục cùng lượt và mức tiêu thụ. |
| SC-004 | `python -m pytest -q tests/integration/test_reviews_and_permissions.py` | Từ chối và duyệt bản cũ được thử tại cả hai điểm duyệt. Thử yêu cầu sai người hoặc phát lại yêu cầu, rồi duyệt đúng phiên bản. Merge, deploy và xóa thiếu quyết định riêng bị chặn. |
| SC-004, cách ly hệ điều hành | `python -m pytest -q tests/integration/test_linux_isolation.py` | Trên Linux có Landlock ABI 3 trở lên và hồ sơ cách ly thử nghiệm, agent sửa tại chỗ một tệp có sẵn và tạo được tệp mới trong vùng được giao. Thử xóa tệp có sẵn và thử thay thế bằng đổi tên. Hệ điều hành từ chối ngay và tệp vẫn còn. Worker ghi được đầu ra riêng và chỉ đọc snapshot. Hệ điều hành chặn ghi vào gate, kết luận, khóa và cấu hình. |
| SC-006 | `python -m pytest -q tests/integration/test_gates.py` | Chặn spec thiếu mục, kế hoạch thiếu đầu ra, tasks sai phạm vi và kết quả kiểm tra lấy từ bản thay đổi khác. |
| SC-007 | `python -m pytest -q tests/integration/test_workflow.py` | Tệp tác vụ hợp lệ có thêm `depends_on` bị từ chối với mã `2`, lý do rõ ràng và 0 phiên AI. |
| SC-008 | `python -m pytest -q tests/integration/test_reviews_and_permissions.py` | Với `plan` và `tasks`, sửa bản làm việc sau khi duyệt rồi kiểm tra nội dung thực tế mà mỗi phiên đọc tại đường dẫn Spec Kit. `plan` dùng đúng đặc tả. `tasks` dùng đúng toàn bộ bộ kế hoạch, gồm tập hợp tệp hợp đồng đã duyệt. Với mỗi bước, làm cho snapshot đã duyệt không thể xác minh rồi kiểm tra bàn giao và 0 phiên mở cho bước đó. |
| SC-009 | `python -m pytest -q tests/integration/test_reviews_and_permissions.py` | Với cả điểm duyệt spec và điểm duyệt kế hoạch, nộp bản sửa đổi cho từng kết quả gate. Gate đạt tạo đúng một điểm duyệt mới. Runner chỉ chuyển bước khi có quyết định duyệt bản sửa đổi đã qua gate. Gate trượt cho phép nộp bản khác ở cùng bước. Gate chưa xác minh bàn giao kèm bằng chứng thiếu. Trong cả 6 ca, điểm duyệt cũ mất hiệu lực và việc đánh giá bản sửa đổi mở 0 phiên AI. |

Mười ba ca SC-002 gồm các tình huống sau.

1. Lỗi gate mới có thể thử lại an toàn sẽ mở một phiên mới ở cùng bước và chuyển chẩn đoán có tham chiếu.
2. Đoạn lỗi giống nguyên văn sẽ bàn giao.
3. Đoạn lỗi chỉ khác timestamp hoặc mã phiên có thể thử lại khi đủ điều kiện.
4. Phiên treo chưa xác nhận dừng sẽ bàn giao kèm định danh và trạng thái.
5. Phiên treo đã dừng an toàn và gate xác minh thiếu đầu ra bắt buộc. Lưu kết luận `fail` và mở đúng một phiên thử lại cùng bước khi đủ điều kiện.
6. Phiên treo đã dừng an toàn nhưng gate chưa xác minh được đầu ra có thiếu hay không. Lưu kết luận `unverified` và bàn giao với 0 phiên thử lại.
7. Cần thử lại khi đã hết lượt sẽ bàn giao.
8. Phiên thử lại cuối đã mở vẫn được chờ và có thể đạt gate.
9. Chạm thời gian sẽ bàn giao, kể cả lúc chờ duyệt.
10. Chạm chi phí sẽ bàn giao, kể cả lúc chờ gate hoặc phiên.
11. Mở phiên khi theo dõi được chi phí trong lúc chạy và các tiền đề khác đã đạt.
12. Mở phiên khi trần chi phí được bảo đảm trong ngân sách còn lại và các tiền đề khác đã đạt.
13. Bàn giao trước khi mở phiên nếu thiếu cả hai năng lực chi phí.

## Thử nghiệm với tác vụ thực tế

Theo [điều kiện thử nghiệm 002](../002-wsx-architecture-baseline/architecture.md#điều-kiện-xem-xét-thử-nghiệm), người phụ trách quyết định thử nghiệm sau khi xem bằng chứng về việc còn lặp, quyền phê duyệt và khả năng truy kết quả hoặc bàn giao. Dùng hồ sơ Linux đã xác minh cách ly, hỗ trợ theo dõi và đối chiếu job, và có năng lực chi phí theo hợp đồng. Chạy lại luồng nghiệm thu thành công với một tác vụ nhỏ đã được giới hạn phạm vi. Lưu các lần phải đọc lại và mẫu bằng chứng của từng bước để đối chiếu với baseline 002.

### Đăng ký hồ sơ `codex-linux`

1. Dùng tài khoản Linux không phải `root`, Bubblewrap có `--disable-userns`, Python hệ thống tại `/usr/bin/python3` và kernel có Landlock ABI 3 trở lên. Cài `wsx`, Codex CLI và các công cụ kiểm tra ở vị trí tin cậy ngoài repo của tác vụ. Chạy `python -m pytest -q tests/integration/test_linux_isolation.py` trước khi thử nghiệm.
2. Đặt `linux-profile.json` trong thư mục trạng thái riêng của runner. Hồ sơ có các trường `schema_version` (`1`), `version`, `owner_keys` (ánh xạ danh tính đến khóa công khai), `workflow`, `bwrap`, `codex`, `checks` (danh sách mảng đối số) và `contracts` (danh sách đường dẫn tương đối với feature). `workflow`, `bwrap`, `codex`, khóa công khai và `provider` dùng đường dẫn tuyệt đối ngoài repo và worktree. Dùng `execution_profile` bằng `codex-linux` trong tệp tác vụ. Cấp thư mục bao quanh cho đầu ra mới của `implement` và giới hạn vùng ghi theo từng bước.
3. Cấu hình `provider` trỏ tới chương trình tin cậy của môi trường thực thi. Chương trình đọc một yêu cầu JSON từ stdin và trả một đối tượng JSON qua stdout, có `schema_version: 1` và đúng `method`. Với `capabilities`, chỉ công bố `mode: metered` khi có `controls_in_flight: true`, `source`, `currency` và `evidence` xác minh được. Với `admit`, áp dụng `max_microunits` cho đúng `operation_id` và `job_id`, trả `admitted: true`, hai định danh đó, `evidence` và `socket`. Socket Unix dành riêng cho job chuyển các yêu cầu API Codex đến nguồn có thẩm quyền giới hạn chi phí. Với `observe`, trả `receipt_id`, `operation_id`, `attempt_id`, `job_id`, `source`, `currency`, `sequence`, `total_microunits`, `final` và `evidence`. Khi `local_ended` là `true`, chỉ xác nhận `final: true` và `pending_effects: false` sau khi đối chiếu tổng thực tế và các tác động còn chờ. Runner bàn giao trước khi mở phiên nếu hồ sơ thiếu năng lực chi phí cần thiết.
4. Lưu quyết định của người phụ trách trong `pilot-approval.json` với `schema_version: 1`, `decision: approve-pilot`, `owner`, `task_sha256`, `profile_sha256` và `workflow_sha256`. Lấy hash tác vụ qua `load_task(...).digest` sau khi đăng ký hồ sơ bằng `load_linux_profile(document, profile_sha256)`. Hai hash còn lại tính trên byte gốc của `linux-profile.json` và YAML workflow. Người phụ trách ký tệp bằng `ssh-keygen -Y sign -n wsx-pilot -f <owner-key> <state-dir>/pilot-approval.json`.
5. Chạy `wsx --state-dir <state-dir> start --task <task-json>`. Luồng duyệt dùng các lệnh `status`, `request` và `submit` như fixture. Agent làm việc trong bản sao riêng của worktree. Runner đối chiếu phạm vi và chép đầu ra sau khi xác minh job đã kết thúc. Worker kiểm tra commit cơ sở kết hợp với snapshot chỉ đọc trong vùng cách ly riêng.
