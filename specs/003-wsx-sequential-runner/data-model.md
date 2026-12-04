# Mô hình dữ liệu runner wsx tuần tự

[Mô hình kiến trúc 002](../002-wsx-architecture-baseline/data-model.md) · [Đặc tả 003](spec.md) · [CLI và phê duyệt](contracts/cli.md) · [Adapter và thực thi](contracts/runner-adapter.md)

## Bản ghi

| Thực thể | Trường chính | Quan hệ và kiểm tra |
| --- | --- | --- |
| Tác vụ | `task_id`, mô tả và phạm vi, repo/worktree, commit cơ sở, vùng ghi theo bước, đường dẫn feature, chủ sở hữu, khóa công khai tin cậy, giới hạn thử lại, thời gian và chi phí, hồ sơ thực thi | Một tác vụ có thể có nhiều lượt. Phạm vi và giới hạn bất biến trong mỗi lượt. Vùng ghi và đường dẫn tính từ gốc hợp lệ, nằm trong worktree sau khi phân giải. |
| Lượt chạy | `run_id`, tác vụ, phiên bản hồ sơ adapter, trạng thái, bước hiện tại, số phiên thử lại đã xác nhận, thời gian và chi phí đã xác minh, khoản giữ chỗ còn mở, mốc cuối | Một lượt có một khóa điều phối, nhiều bước, tối đa một phiên hoặc một gate chưa giải quyết tại một thời điểm. Lần thử đầu mỗi bước không tính vào giới hạn thử lại. |
| Khai báo bước | `step_id`, thứ tự, vai trò, skill hoặc đầu vào duyệt, danh sách đầu ra, `gate_id` và phiên bản gate, chính sách quyền, thời hạn im lặng | Khóa bởi lượt và mã bước. Bản đã giải quyết được lưu cùng hash workflow và hồ sơ tin cậy. Runner dùng khai báo để chọn bước sau. |
| Lần thử và ý định | `attempt_id`, lượt, bước, số thứ tự tại bước, trạng thái, mã thao tác duy nhất, biên nhận bắt đầu hoặc vắng mặt, mã job và mã phiên, lần tiến độ cuối, chứng cứ dừng, dấu vết chi phí, tham chiếu đầu ra | Một bước AI có một hoặc nhiều lần thử. Khóa duy nhất theo lượt, bước và thứ tự. Cấp mã và lưu ý định trước lời gọi mở phiên. Giữ chỗ thử lại đến khi xác minh phiên đã mở hoặc chưa từng mở. |
| Snapshot đầu ra | `snapshot_id`, lượt/bước/lần thử, manifest chuẩn hóa, SHA-256, phạm vi, vị trí bản sao chỉ đọc, tham chiếu nguồn và nguồn gốc revision nếu có | Manifest là JSON UTF-8 theo lược đồ cố định, chứa các đường dẫn tương đối theo thứ tự xác định, loại tệp hợp lệ và hash nội dung từng tệp. Hash phiên bản tính trên chính manifest đã lưu. Snapshot của bước sau dẫn tới phiên bản đầu vào đã duyệt. Thay đổi có thẩm quyền khi đang chờ duyệt tạo ứng viên mới, gắn với lần thử gốc và bằng chứng sửa đổi. |
| Đầu vào đã duyệt | `operation_id`, danh sách quyết định duyệt và hash snapshot, manifest tệp tại đường dẫn quy ước, biên nhận kiểm tra vùng chỉ đọc | Gắn với một lần thử của `plan` hoặc `tasks`. Cấp quyền mở phiên khi biên nhận xác nhận đúng tập hợp tệp và nội dung đã duyệt. |
| Kết quả gate | `gate_execution_id`, mã thao tác, định danh và phiên bản gate, lượt/bước/lần thử, loại đầu vào (`attempt_output` hoặc `review_revision`), hash snapshot nếu có, kết luận, kết quả kiểm tra, tham chiếu bằng chứng, trạng thái dừng | Kết luận `pass`, `fail` hoặc `unverified`. Biên nhận chỉ có hiệu lực với đúng bộ định danh và đầu vào. Khi thiếu snapshot, căn cứ kiểm tra phải chỉ rõ đầu ra bắt buộc nào đã xác minh là thiếu hoặc bằng chứng nào chưa đủ để xác định. |
| Đoạn lỗi và so sánh | Định danh gate/bước/lượt, lần thử nguồn, hash đoạn, mốc byte đầu/cuối, tham chiếu bản ghi bất biến, tham chiếu đoạn đối chiếu và kết luận | So từng byte với mọi đoạn hợp lệ trước đó của cùng gate tại cùng bước của lượt. Hash hỗ trợ tìm đoạn, phép so byte quyết định. Chẩn đoán gửi cho lần thử mới là bản dẫn xuất có tham chiếu đến nhật ký gốc. |
| Mức tiêu thụ | Khoảng hoạt động `segment_id`, đồng hồ đơn điệu, mốc và nguồn xác minh, số nanô giây đã cộng; khoản giữ chỗ chi phí, nguồn đo, mã biên nhận/mốc đơn điệu của sổ chi phí và tổng theo lần thử | Cộng mỗi khoảng và biên nhận một lần. Chi phí tính bằng đơn vị nguyên của một loại tiền cho cả lượt. Khi dùng trần phiên, giữ phần ngân sách tương ứng và đối chiếu tổng có thẩm quyền trước quyết định tiếp theo. |
| Điểm duyệt và quyết định | `review_id`, lượt, bước duyệt, snapshot và hash phiên bản, danh tính người phụ trách, định danh yêu cầu, chữ ký, quyết định, lý do tùy chọn và thời điểm | Chỉ một điểm duyệt có hiệu lực cho ứng viên hiện tại. `approve` hoặc `reject` chỉ có hiệu lực khi khớp điểm duyệt, phiên bản và người được chỉ định. Bản mới đã qua gate có `review_id` mới. |
| Yêu cầu sửa đổi | Định danh yêu cầu và đích hiện hành, lượt và bước duyệt, hash ứng viên, chứng cứ nguồn và phạm vi, `gate_execution_id` | Mỗi yêu cầu đã xác minh gắn với một ứng viên bất biến và một ý định gate. Sau kết luận trượt, cấp đích mới chỉ nhận `revise`. Yêu cầu cho đích cũ mất hiệu lực khi thu hồi hoặc thay đích. |
| Checkpoint và sự kiện | `run_id`, `sequence`, trạng thái, bước/lần thử hiện tại, bộ đếm, tham chiếu quyết định và bằng chứng, thời điểm ghi | Số thứ tự tăng, duy nhất theo lượt. Thêm sự kiện và cập nhật checkpoint cùng giao dịch. Bằng chứng lớn nằm trong kho bảo vệ và phải bền vững trước khi giao dịch tham chiếu tới. |
| Bàn giao | `handoff_id`, lượt/bước/lần thử, job và phiên nếu biết, trạng thái gần nhất, lý do, mức tiêu thụ, kết quả đã xác minh, mục còn mở, rủi ro khi chạy lại, người nhận và yêu cầu bổ sung | Có thể có nhiều bản ghi bàn giao trong lịch sử lượt. Chỉ bàn giao do thiếu bằng chứng có thể mở lại bằng yêu cầu có chữ ký của người phụ trách cho đúng bản bàn giao. |

## Chuyển trạng thái

| Từ | Điều kiện | Đến |
| --- | --- | --- |
| `ready` | Phạm vi, quyền, mức dùng và năng lực chi phí hợp lệ. Ghi ý định trước khi gọi bộ giám sát. | `launch_pending` |
| `launch_pending` | Liên kết biên nhận mở phiên với đúng lần thử và lưu checkpoint. | `running` |
| `running` | Có tín hiệu cho phép tiếp tục chờ trong giới hạn. Ghi căn cứ nếu có dấu hiệu treo. | `running` |
| `running` | Xác nhận phiên đã kết thúc hoặc dừng an toàn. Lưu tham chiếu đầu ra, kể cả trường hợp thiếu, rồi lưu ý định gate. | `gate_pending` |
| `gate_pending` | Gate đầu ra phiên đạt và kết quả đã lưu. Còn bước AI, bước duyệt hoặc đã kết thúc danh sách. | `ready`, `awaiting_review` hoặc `completed` |
| `gate_pending` | Gate đầu ra phiên trượt, gồm trường hợp đã xác minh thiếu đầu ra sau khi phiên treo dừng an toàn. Lỗi mới, chạy lại an toàn và còn quyền mở thử lại. | `ready` ở cùng bước |
| `gate_pending` | Gate chưa xác minh, gồm trường hợp chưa đủ bằng chứng về đầu ra sau khi phiên treo dừng an toàn. | `handed_off` |
| `awaiting_review` | Người phụ trách duyệt đúng ứng viên hoặc từ chối đúng ứng viên. | `ready` hoặc `rejected` |
| `awaiting_review` | Người phụ trách gửi ứng viên sửa đổi đã xác minh nguồn và phạm vi. Thu hồi đích cũ và lưu ý định gate cùng giao dịch. | `gate_pending` với loại `review_revision` |
| `gate_pending` | Gate bản sửa đổi đạt. | `awaiting_review` với đúng một `review_id` mới cho ứng viên đã qua gate |
| `gate_pending` | Gate bản sửa đổi trượt. | `awaiting_review` tại cùng bước với đích mới chỉ nhận `revise` |
| Đang điều phối | Chạm thời gian hoặc chi phí, lỗi lặp, cần thử lại khi hết lượt, hoặc thiếu căn cứ an toàn. | `handed_off` |
| Lượt bị gián đoạn | Đối chiếu checkpoint, trạng thái job, gate, snapshot và mức dùng. | Dùng kết quả gate lưu, nối đúng job, kiểm tra gate lại khi an toàn hoặc bàn giao |
| `handed_off` do thiếu bằng chứng | Người phụ trách yêu cầu tiếp tục có chữ ký, bằng chứng đã xác minh và hành động kế tiếp đủ điều kiện. | Tiếp tục cùng lượt từ trạng thái đã đối chiếu |
| `handed_off` do thiếu bằng chứng | Quyền, bằng chứng hoặc giới hạn chưa đáp ứng. | `handed_off` |

Ghi căn cứ trước khi mở lại hoặc chuyển bước. Nếu thiếu xác nhận dừng, bàn giao giữ mã job và trạng thái quan sát được. Khi thời gian hoặc chi phí đã chạm trần, runner dừng điều phối, yêu cầu dừng theo quyền hiện có và lưu chứng cứ phản hồi. Bằng chứng đến muộn vẫn truy được trên lịch sử lượt. Quy tắc sử dụng bằng chứng và hồ sơ thực thi nằm trong [hợp đồng adapter](contracts/runner-adapter.md).
