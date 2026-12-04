# Hợp đồng runner, adapter và môi trường thực thi

[Kiến trúc 002](../../002-wsx-architecture-baseline/contracts/runner-adapter.md) · [Mô hình dữ liệu](../data-model.md)

## Adapter Spec Kit

Adapter xuất khai báo phiên bản 1 với `adapter_id`, hash workflow/hồ sơ và danh sách bước có thứ tự. Bước AI khai báo `step_id`, `role: agent`, `invocation`, đầu ra, phạm vi ghi và định danh gate cố định. Bước người phụ trách khai báo `role: reviewer`, nguồn snapshot đã đạt gate, đầu vào quyết định và hành động khi từ chối. Adapter đọc [workflow SDD](../../../.specify/workflows/speckit/workflow.yml) từ nguồn tin cậy và ánh xạ các lệnh được phép sang skill Codex cục bộ. Runner tiêu thụ khai báo này qua hợp đồng chung.

| Bước | Cách gọi và đầu ra | Gate hoặc quyết định |
| --- | --- | --- |
| `specify` | `$speckit-specify`, `spec.md` tại thư mục feature đã gán | Kiểm tra đường dẫn, nguồn gốc lần thử và các mục kịch bản/nghiệm thu, yêu cầu và tiêu chí thành công theo schema mục bắt buộc của hồ sơ, hỗ trợ tiêu đề tiếng Việt. |
| `review-spec` | Snapshot của `spec.md` đã đạt | `speckit_review_spec_verdict`. Chỉ `approve` cho phép lập kế hoạch với bản này. |
| `plan` | `$speckit-plan`, bộ tệp `plan.md`, `research.md`, `data-model.md`, `quickstart.md` và các hợp đồng đã khai báo khi có giao diện | Kiểm tra bộ đầu ra theo hồ sơ và liên kết đúng snapshot spec được duyệt. |
| `review-plan` | Snapshot của cả bộ đầu ra kế hoạch đã đạt | `speckit_review_plan_verdict`. Chỉ `approve` cho phép tạo danh sách công việc từ bộ này. |
| `tasks` | `$speckit-tasks`, `tasks.md` với danh sách tiền đề và mục công việc có mã, đường dẫn, tham chiếu yêu cầu và phụ thuộc có thể đọc tự động | Kiểm tra hash bộ đầu vào đã duyệt qua bản ghi runner, các tiền đề bắt buộc, mã duy nhất, phụ thuộc hợp lệ và đường dẫn thuộc phạm vi cho phép. |
| `implement` | `$speckit-implement`, thay đổi dưới phạm vi đã giao và báo cáo phiên | Kiểm tra phạm vi bản thay đổi so với commit cơ sở và tự chạy các kiểm tra đã khai báo trong hồ sơ tin cậy trên snapshot đó. Báo cáo phiên chỉ dùng để tìm đầu ra. |

## Cấp bản đã duyệt tại đường dẫn Spec Kit đọc

Với `plan`, khai báo đầu vào gồm `spec.md` đã duyệt. Với `tasks`, khai báo gồm đặc tả đó và mọi tệp trong manifest kế hoạch đã duyệt, kể cả đúng tập hợp tệp `contracts/` nếu có. Bộ giám sát chuẩn bị vùng riêng của lần thử, đặt các bản từ kho snapshot ở chế độ chỉ đọc tại đường dẫn tương ứng trong `feature_dir` và cấp vùng ghi riêng cho đầu ra. Các phiên đọc tệp theo đường dẫn Spec Kit dùng. Hồ sơ che các bản làm việc cùng tên và tệp hợp đồng ngoài manifest, đồng thời loại các đường dẫn ghi khác tới snapshot.

Runner xác minh quyết định duyệt và nội dung snapshot, đối chiếu biên nhận chuẩn bị vùng làm việc với manifest và `operation_id`, rồi mới cho phép mở phiên. Mọi lần thử lại đều thực hiện bước xác minh này. Nếu không thể xác minh nguồn hoặc bảo đảm phiên đọc đúng bản đã duyệt, runner bàn giao trước khi mở phiên. Gate của bước đối chiếu đầu vào qua biên nhận của lần thử. [Mô hình đầu vào đã duyệt](../data-model.md#bản-ghi)

## Gọi phiên và theo dõi

Runner gửi yêu cầu có `run_id`, `step_id`, `attempt_id`, `operation_id`, vai trò, skill, thông tin phạm vi, snapshot đầu vào, chẩn đoán có tham chiếu nếu thử lại, đường dẫn ghi kết quả, chính sách quyền và giới hạn còn lại. Bộ giám sát độc lập nhận và trả JSON phiên bản 1 qua giao diện cục bộ do cấu hình tin cậy chọn. Giao diện có các thao tác sau.

| Thao tác | Cam kết |
| --- | --- |
| `capabilities` | Công bố định danh hồ sơ, quyền cách ly, khả năng theo dõi theo mã thao tác, nguồn thời gian và nguồn chi phí theo lượt/lần thử. Runner xác minh hồ sơ và căn cứ năng lực trước khi dùng. |
| `prepare(operation_id, inputs)` | Với bước dùng bản đã duyệt, chuẩn bị vùng làm việc cho mã thao tác và trả biên nhận gồm manifest, các đường dẫn và kết quả xác minh chế độ chỉ đọc. Lời gọi có thời hạn và chỉ chuẩn bị vùng làm việc. |
| `start(operation_id, request)` | Ghi biên nhận ánh xạ một mã thao tác đến tối đa một job. Với bước có đầu vào đã duyệt, dùng đúng vùng đã chuẩn bị theo biên nhận và chỉ khởi chạy khi ràng buộc đó vẫn còn hiệu lực. Gửi lại cùng yêu cầu trả biên nhận cũ. Nếu xác nhận chưa từng mở, runner có thể tiếp tục ý định đã lưu khi vẫn đáp ứng giới hạn. |
| `observe(operation_id)` | Trả mã job/phiên, số thứ tự quan sát, trạng thái, mốc tiến độ, snapshot hoặc đường dẫn đầu ra và bằng chứng chi phí. Phân biệt đã xác nhận chưa từng mở, đang chạy, đã kết thúc, đã dừng an toàn và chưa xác minh. |
| `stop(operation_id)` | Yêu cầu dừng có ghi dấu vết. Xác nhận dừng cần căn cứ đúng job, tiến trình liên quan và tác động còn chờ, kể cả ở nhà cung cấp khi áp dụng. |
| `reconcile(run_id)` | Trả các biên nhận bền vững còn thiếu cho phiên, giới hạn, ranh giới thời gian hoạt động đã xác minh và chi phí phát sinh trong lúc runner vắng mặt. Mỗi biên nhận có định danh để khử trùng lặp. |

Năng lực chi phí phải có số tiền, loại tiền, nguồn và mốc hoặc số thứ tự có thể đối chiếu. Với đo trong lúc chạy, xác minh khả năng quy chi phí và dừng hoặc giới hạn phần tiêu thụ đang xử lý. Với cam kết trần, giữ chỗ trước khi mở và yêu cầu xác nhận tổng thực tế để giải phóng phần chưa dùng. Khi đã chạm trần thời gian hoặc chi phí, runner bàn giao ngay cả khi còn chờ gate hay duyệt. Mất khả năng xác minh trong lúc theo dõi dẫn đến bàn giao cùng trạng thái job hoặc gate đã biết. Mọi lời gọi theo dõi và kiểm tra đều có thời hạn trả lời theo thời gian còn lại. Bộ giám sát cung cấp trạng thái trung gian để runner tiếp tục kiểm tra giới hạn khi phiên hoặc gate còn chạy.

Sau gián đoạn, runner dùng biên nhận và snapshot đã xác minh cho đúng lần thử. Chỉ chạy lại gate nếu phiên và gate trước đã kết thúc hoặc dừng an toàn, snapshot còn nguyên, gate cho phép chạy lại và ngân sách thời gian/chi phí còn hiệu lực. Trạng thái mơ hồ giữ là chưa xác minh. Sự kiện từ agent, mã thoát và báo cáo của bước được đối chiếu cùng kết quả thu độc lập từ môi trường thực thi.

## Gọi gate

Runner cấp `gate_execution_id` và `operation_id` riêng, kèm lượt, bước, lần thử, loại đầu vào, snapshot hoặc chứng cứ thu đầu ra, phiên bản gate và giới hạn còn lại. Gate từ hồ sơ tin cậy trả `pass`, `fail` hoặc `unverified` với bộ định danh đó, tham chiếu đầu ra, kết quả kiểm tra và nhật ký. Với lỗi có thể đối chiếu, trả tham chiếu và khoảng byte của đoạn lỗi nguyên văn. Gate chỉ được phép kết luận đạt khi đủ bằng chứng về định danh, phạm vi và nội dung.

Sau khi xác nhận phiên treo đã dừng an toàn, runner gọi gate với loại `attempt_output` và bằng chứng thu được của đúng lần thử. Gate trả `fail` khi xác minh được đầu ra bắt buộc bị thiếu, rồi runner áp dụng điều kiện thử lại. Nếu bằng chứng chưa đủ xác định đầu ra có thiếu hay không, gate trả `unverified`, ghi phần còn thiếu và runner bàn giao. Khi chưa xác nhận dừng an toàn, runner bàn giao cùng định danh và trạng thái quan sát được của phiên.

Với bản sửa đổi của người phụ trách, runner gọi lại gate của bước đã tạo tài liệu với loại `review_revision`. Yêu cầu gắn với snapshot ứng viên, lần thử gốc và đầu vào đã duyệt của bước gốc nếu có. Áp dụng kết quả theo luồng duyệt của CLI. [Hợp đồng phê duyệt](cli.md#xem-trạng-thái-và-tiếp-tục)

Hồ sơ Linux chạy thật đặt gate, khóa, cấu hình, chứng từ và trạng thái ngoài worktree, trong vùng ghi riêng của runner. Phiên agent và tiến trình kiểm tra không có quyền sửa các vùng này. Bản cơ sở, metadata Git dùng chung và thông tin xác thực để merge hoặc deploy nằm ngoài quyền ghi và sử dụng của phiên. Hồ sơ áp dụng Landlock trước khi mở agent. Trong vùng ghi được giao, kernel cho phép tạo và sửa tệp tại chỗ, đồng thời từ chối xóa hoặc thay thế tệp bằng đổi tên ngay khi thực hiện. Runner bàn giao nếu chưa xác minh được chính sách quyền. [Thiết kế quyền hệ thống tệp](../research.md#chặn-xóa-trong-vùng-ghi)

Gate kiểm tra đường dẫn sau phân giải và thu snapshot chỉ đọc trước khi xác nhận. Các lệnh kiểm tra lấy từ hồ sơ tin cậy và chạy trong worker cách ly, với stdout/stderr được thu riêng. Tiến trình gate tin cậy ghi kết quả sau khi đối chiếu danh tính, snapshot và lần thực thi.
