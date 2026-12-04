# Kiến trúc đề xuất cho wsx

## Căn cứ và phạm vi

Tài liệu này mô tả kiến trúc đề xuất của wsx ở mức thiết kế. Phạm vi đề xuất cho lần thử nghiệm đầu tiên là một luồng tuần tự với một adapter Spec Kit. Việc chọn ngôn ngữ triển khai, cách mở phiên AI và định dạng tệp trạng thái thuộc quyết định triển khai sau. [Đặc tả](spec.md) · [Kế hoạch](plan.md)

| Nguồn | Căn cứ sử dụng |
| --- | --- |
| Hiến chương wsx | Quy định các ràng buộc vận hành bắt buộc, gồm giới hạn thực thi, quyền tối thiểu, bảo vệ gate và quyền phê duyệt của người phụ trách. [Hiến chương](../../.specify/memory/constitution.md) |
| Ý tưởng wsx | Cung cấp bối cảnh tách việc điều phối bằng script khỏi phần AI cần suy luận. Lộ trình bắt đầu với một adapter chạy tuần tự, có trạng thái và gate. Các bước sau mở rộng sang chạy song song, nhiều kit, phụ thuộc giữa tác vụ và dashboard. [Ý tưởng và lộ trình](../../idea.txt) |
| Workflow SDD hiện có | YAML khai báo luồng `specify` → `plan` → `tasks` → `implement`, với gate duyệt đặc tả trước khi lập kế hoạch và gate duyệt kế hoạch trước khi tạo danh sách công việc. [Workflow SDD](../../.specify/workflows/speckit/workflow.yml) |
| Hợp đồng runner–adapter | Mô tả luồng trao đổi đề xuất, gồm khai báo cách gọi, đầu ra mong đợi, gate xác nhận bước và thông tin runner thu khi theo dõi lượt chạy. [Hợp đồng adapter](contracts/runner-adapter.md) |

## Kiến trúc

wsx điều phối tác vụ từ khi tiếp nhận đến khi hoàn tất hoặc bàn giao. Runner dùng script để chọn bước, chờ kết quả, phát hiện dấu hiệu treo, chạy gate và quyết định thử lại hoặc dừng. Gate là điểm xác nhận điều kiện phải đạt trước khi chuyển bước. [Hiến chương](../../.specify/memory/constitution.md)

| Vai trò | Trách nhiệm |
| --- | --- |
| Runner | Đọc luồng từ adapter, mở và theo dõi phiên, thu đầu ra, chạy gate kỹ thuật, lưu checkpoint và chuyển bước hoặc bàn giao. |
| Kit và adapter | Kit cung cấp lệnh và quy trình chuyên môn. Adapter khai báo định danh kit, thứ tự hoặc điều kiện chọn bước, vai trò, cách gọi, đầu ra mong đợi, tham chiếu gate và tiêu chí đạt. Kit hoặc phiên trả định danh job nếu có, trạng thái và kết quả hoặc vị trí đầu ra cho runner. |
| AI | Mỗi phiên nhận đúng một bước cần suy luận cùng phạm vi và ngữ cảnh cần thiết, rồi ghi đầu ra vào vị trí được chỉ định. Phiên mới có thể nhận cùng bước để sửa lỗi nếu đủ điều kiện thử lại. |
| Người phụ trách | Duyệt đặc tả và kế hoạch tại các điểm duyệt của kit, quyết định các thao tác cần phê duyệt và tiếp nhận bàn giao khi runner dừng. |

Ví dụ tuần tự dùng tác vụ `WSX-01` để bổ sung một tính năng trong một thư mục spec được giao, với kit Spec Kit, adapter Spec Kit và người phụ trách dự án được chỉ định khi nhận tác vụ. Các mã bước và thứ tự bên dưới lấy từ YAML SDD. Cột đầu ra và tiêu chí minh họa phần adapter đề xuất cần khai báo cho tác vụ này. [Mô hình dữ liệu](data-model.md#tác-vụ-bước-và-lượt-chạy) · [Workflow SDD](../../.specify/workflows/speckit/workflow.yml)

| Vị trí và mã bước | Vai trò và cách gọi | Đầu ra và tiêu chí gate áp dụng |
| --- | --- | --- |
| 1 · `specify` | Runner gọi `speckit.specify` qua adapter trong một phiên AI. | Đặc tả của tác vụ. Gate kỹ thuật xác nhận tài liệu đúng vị trí và đủ mục bắt buộc. |
| 2 · `review-spec` | Người phụ trách xem đặc tả và ghi quyết định qua `speckit_review_spec_verdict`. | Quyết định gắn với bản đặc tả được xem. `approve` cho phép lập kế hoạch, `reject` kết thúc luồng theo YAML. |
| 3 · `plan` | Runner gọi `speckit.plan` trong một phiên AI. | Kế hoạch của đặc tả đã duyệt. Gate kỹ thuật xác nhận đầu ra đủ thành phần đã khai báo. |
| 4 · `review-plan` | Người phụ trách xem kế hoạch và ghi quyết định qua `speckit_review_plan_verdict`. | Quyết định gắn với bản kế hoạch được xem. `approve` cho phép tạo danh sách công việc, `reject` kết thúc luồng theo YAML. |
| 5 · `tasks` | Runner gọi `speckit.tasks` trong một phiên AI. | Danh sách công việc. Gate kỹ thuật đối chiếu phạm vi và các tiền đề với kế hoạch đã duyệt. |
| 6 · `implement` | Runner gọi `speckit.implement` trong một phiên AI cho phần việc đã giao. | Thay đổi và kết quả kiểm tra thuộc phần việc đã giao. Gate kỹ thuật xác nhận các kiểm tra do adapter khai báo đạt trên đúng đầu ra. |

Ở mỗi bước AI, runner truyền phạm vi, mã lượt, mã bước, mã lần thử, quyền cần thiết và nơi ghi kết quả. Runner theo dõi đúng phiên hoặc job, thu đầu ra, kiểm tra theo khai báo và ghi kết quả trước khi chuyển bước. Tại bước duyệt, người phụ trách ghi quyết định và runner lưu quyết định cùng bản được duyệt vào checkpoint. Nếu quyết định là `reject`, runner kết thúc luồng theo YAML và ghi lý do nếu người phụ trách đã cung cấp. Khi cần bàn giao, runner gửi trạng thái đã lưu, bằng chứng và việc còn mở. Khi thay kit, adapter mới cung cấp cùng các thông tin và trao đổi này để runner giữ nguyên logic điều phối. [Hợp đồng adapter](contracts/runner-adapter.md) · [Workflow SDD](../../.specify/workflows/speckit/workflow.yml)

## Luồng điều phối

### Chọn bước, theo dõi và xác nhận kết quả

1. Runner tiếp nhận tác vụ, ghi giới hạn và khởi tạo lượt chạy. Script chọn bước theo thứ tự hoặc điều kiện của adapter. Khi bước cần suy luận, runner ghi mã lần thử, mở một phiên AI cho bước đó và liên kết phiên hoặc job được trả về với lần thử.
2. Runner theo dõi trạng thái, tiến độ và mức tiêu thụ trong lúc chờ. Khi có bằng chứng đúng phiên hoặc job đã kết thúc hoặc đã dừng an toàn, runner thu đầu ra và mã thoát nếu có, rồi đối chiếu mã lượt, bước, lần thử và phạm vi đầu ra cần kiểm tra. Một mã thoát hoặc báo cáo của phiên chỉ xác nhận phần công việc mà bằng chứng đó bao quát.
3. Runner chạy gate kỹ thuật được khai báo cho bước trên phần đầu ra đã đối chiếu. Runner lưu kết luận đạt, trượt hoặc chưa xác minh cùng bằng chứng và ghi checkpoint sau mỗi bước trước khi chuyển tiếp. Khi gate đạt, runner chọn bước kế tiếp theo adapter hoặc ghi hoàn tất nếu đã hết bước. Nếu bước kế tiếp cần duyệt, runner chờ quyết định của người phụ trách. Khi gate trượt, runner áp dụng [quy tắc thử lại và bàn giao](#gate-trượt-và-bàn-giao). Khi kết quả còn chưa xác minh, runner đối chiếu theo [luồng phục hồi](#phục-hồi-sau-gián-đoạn) trước khi quyết định tiếp tục.

Checkpoint là mốc trạng thái đã lưu của lượt chạy. Runner cập nhật mốc khi mở lần thử, khi có căn cứ mới ảnh hưởng đến quyết định và sau từng bước. Phiên sau nhận ngữ cảnh qua tệp trạng thái, nhật ký và tệp kết quả liên kết với mốc này. [Mô hình dữ liệu](data-model.md#tác-vụ-bước-và-lượt-chạy)

| Bản ghi | Dữ liệu runner lưu |
| --- | --- |
| Lượt chạy | Mã lượt, mã tác vụ, bước hiện tại, trạng thái, phần giới hạn thử lại/thời gian/chi phí đã dùng, vị trí trạng thái đã lưu và tham chiếu nhật ký, đầu ra. |
| Lần thử | Mã lần thử, mã lượt và bước, định danh phiên hoặc job nếu có, dấu hiệu tiến độ, mốc bắt đầu và kết thúc kèm căn cứ khi xác định được, tham chiếu đầu ra và kết quả gate. |
| Kết quả gate | Tham chiếu gate, phạm vi kiểm tra, kết luận đạt/trượt/chưa xác minh và bằng chứng gắn với đúng lần thử và đầu ra. |

### Khi phiên có dấu hiệu treo

Nếu tác vụ còn trong mọi giới hạn và tiến độ ngừng cập nhật hoặc trạng thái có dấu hiệu bất thường, runner ghi mã lần thử, định danh đúng phiên hoặc job, mốc tiến độ cuối, tín hiệu trạng thái quan sát được và mức tiêu thụ hiện tại. Ví dụ, trạng thái chờ một công việc nền đã xác định có thể giải thích vì sao nhật ký của phiên tạm thời trống. Runner lưu căn cứ cho quyết định tiếp theo. [Chuyển trạng thái dự kiến](data-model.md#chuyển-trạng-thái-dự-kiến)

- **Chờ tiếp** nếu có bằng chứng đúng job vẫn tiến triển hoặc đang chờ hợp lệ. Runner tiếp tục theo dõi trong giới hạn đã đặt.
- **Kiểm tra và thử lại nếu đủ điều kiện** khi runner xác nhận đúng phiên hoặc job đã kết thúc hoặc đã dừng an toàn theo quyền hiện có. Runner thu đầu ra và chạy gate. Nếu gate trượt, runner chỉ mở lần thử mới khi xác nhận việc chạy lại an toàn và đáp ứng [quy tắc thử lại](#gate-trượt-và-bàn-giao).
- **Bàn giao** nếu thiếu căn cứ để chờ tiếp, xác nhận lần trước đã dừng an toàn hoặc thử lại an toàn. Runner ghi phần chưa xác minh và điều người phụ trách cần kiểm tra. Nếu chạm bất kỳ giới hạn nào trong lúc theo dõi, runner chuyển sang bàn giao.

### Gate trượt và bàn giao

Tác vụ đặt ba giới hạn riêng cho số lần thử lại, thời gian và chi phí. Runner theo dõi mức đã dùng của cả tác vụ qua các lần thử và lần tiếp tục. Nếu chạm bất kỳ giới hạn nào, runner dừng điều phối, lưu giới hạn đã chạm và mức tiêu thụ, rồi bàn giao. Nếu còn phiên hoặc job chưa xác nhận đã dừng, runner ghi định danh và trạng thái quan sát được để người phụ trách xử lý.

Khi gate trượt, runner lưu tham chiếu gate, phạm vi, kết luận và bằng chứng. Để xác định lỗi có lặp y hệt hay không, runner đối chiếu bằng chứng lỗi của lần này với lỗi đã ghi của cùng bước. Bản ghi so sánh giữ tham chiếu đến lần thử và đoạn nhật ký dùng để đối chiếu, dấu vết lỗi như mã và nội dung chẩn đoán nếu có, cùng kết luận và căn cứ so sánh. [Mô hình dữ liệu](data-model.md#tác-vụ-bước-và-lượt-chạy) · [Hiến chương](../../.specify/memory/constitution.md)

| Điều kiện | Quyết định và bằng chứng |
| --- | --- |
| Gate trượt, lỗi chưa lặp y hệt và còn trong cả ba giới hạn | Khi có căn cứ chạy lại an toàn, runner lọc nhật ký để giữ phần lỗi liên quan đến bước và lưu phần đã lọc cùng tham chiếu nhật ký gốc và kết quả so sánh. Runner mở phiên AI mới cho cùng bước với mã lần thử mới và chuyển phần lỗi đã lọc cho phiên đó. |
| Gate trượt, lỗi lặp y hệt dù còn trong cả ba giới hạn | Runner dừng và bàn giao cho người phụ trách. Bản bàn giao dẫn tới hai dấu vết lỗi, bước đang dở và việc cần xử lý. |
| Chạm bất kỳ giới hạn nào | Runner dừng và bàn giao cho người phụ trách, kèm giới hạn đã chạm, mức đã dùng và bằng chứng hiện có. Điều kiện này áp dụng cả khi đang chờ phiên hoặc chưa có kết luận gate. |

Nếu thiếu căn cứ đối chiếu lỗi hoặc xác nhận việc chạy lại an toàn, runner ghi phần chưa xác minh và bàn giao. Bản bàn giao trỏ tới checkpoint và ghi mã lượt, mã bước, lần thử hoặc job nếu có, lý do dừng, kết quả đã xác minh, việc còn mở, rủi ro khi chạy lại, người tiếp nhận và việc cần duyệt. Với phần chưa xác minh, runner ghi bằng chứng người tiếp nhận cần bổ sung.

### Phục hồi sau gián đoạn

Runner đọc checkpoint của lượt đang dở, lấy lại bước hiện tại và phần giới hạn đã dùng, rồi đối chiếu với dấu vết phát sinh sau mốc lưu nếu có. Runner kiểm tra mã lượt, mã bước, mã lần thử, định danh phiên hoặc job, vị trí và phạm vi đầu ra, cùng bằng chứng gate tương ứng. Nếu xác định được tác vụ đã chạm bất kỳ giới hạn nào, runner áp dụng quy tắc dừng và bàn giao. [Chuyển trạng thái dự kiến](data-model.md#chuyển-trạng-thái-dự-kiến)

| Căn cứ khi đối chiếu | Quyết định của runner |
| --- | --- |
| Kết quả gate đã được xác minh cho đúng lần thử và đúng phạm vi đầu ra | Dùng kết quả đó và lưu căn cứ vào checkpoint. Gate đạt dẫn đến bước kế tiếp, điểm duyệt hoặc hoàn tất. Gate trượt đi theo quy tắc thử lại và bàn giao với mức tiêu thụ đã dùng. |
| Đúng job còn hoạt động và có căn cứ chờ hợp lệ | Nối theo dõi job đó trong giới hạn hiện có, ghi tín hiệu đã đối chiếu và chờ bằng chứng kết thúc hoặc dừng an toàn trước khi chạy gate. |
| Kết quả gate chưa rõ, phiên đã kết thúc hoặc đã dừng an toàn, đầu ra đúng phạm vi còn truy được | Chạy lại gate nếu xác minh việc kiểm tra lại an toàn, lần kiểm tra cũ đã kết thúc hoặc được dừng an toàn và tác vụ còn trong mọi giới hạn. Lưu kết quả và căn cứ phục hồi trước khi áp dụng nhánh đạt hoặc trượt. |
| Chưa xác nhận được định danh, phạm vi, mức tiêu thụ hoặc điều kiện chạy lại an toàn | Ghi phần chưa xác minh và bàn giao checkpoint, kết quả đã xác minh, việc còn mở, rủi ro khi chạy lại và bằng chứng cần bổ sung cho người phụ trách. |

Dấu tích trong danh sách công việc và báo cáo phiên giúp tìm bằng chứng. Kết luận gate cần kết quả kiểm tra gắn với đúng lần thử và đầu ra.

### Quyền thực thi và điểm phê duyệt

| Điểm quyết định | Thẩm quyền và điều kiện |
| --- | --- |
| Trước khi mở phiên | Runner kiểm tra giới hạn thử lại, thời gian và chi phí, rồi cấp cho agent quyền tối thiểu cần để xử lý bước và ghi đầu ra trong phạm vi được giao. |
| Sau khi phiên kết thúc | Runner chạy gate kỹ thuật trên đầu ra đúng phạm vi. Script gate nằm ngoài worktree của tác vụ và quyền của agent loại trừ thao tác sửa gate. Runner ghi bằng chứng trước khi chuyển bước. |
| Trước bước `plan` và `tasks` | Người phụ trách duyệt lần lượt bản đặc tả và kế hoạch tại `review-spec` và `review-plan`. Runner lưu quyết định theo đúng bản được duyệt và chỉ chuyển tiếp khi quyết định là `approve`. |
| Trước merge, deploy hoặc xóa | Người phụ trách phải phê duyệt thao tác tương ứng. Runner chờ phê duyệt này kể cả khi các gate kỹ thuật và các điểm duyệt spec/plan đã đạt. Với pull request, các điểm chưa tuân thủ hiến chương phải được xử lý trước khi merge. |

Khi mở rộng sang chạy song song, runner phải cấp worktree riêng cho từng tác vụ và giữ tổng số phiên đồng thời trong `max_sessions`. Với tác vụ có `depends_on`, runner chỉ mở phiên khi mọi tác vụ tiền đề đã đạt gate và đã được merge vào nhánh cơ sở. Việc merge vẫn cần người phụ trách phê duyệt. [Hiến chương](../../.specify/memory/constitution.md) · [Workflow SDD](../../.specify/workflows/speckit/workflow.yml)

## Điều kiện xem xét thử nghiệm

Hồ sơ đánh giá đang ở trạng thái `needs-clarification`. Người phụ trách xem xét thử nghiệm một luồng tuần tự với một adapter Spec Kit sau khi xác nhận phần điều phối còn lặp dù đã áp dụng cơ chế hiện có, và có cách truy kết quả hoặc bàn giao về đúng lượt chạy. [Quyết định đánh giá](../../.specify/assessments/phan-tich-idea-trong-idea-txt/decision.md)

| Điều kiện cần xác minh | Bằng chứng cần bổ sung |
| --- | --- |
| Còn phải đọc lại tiến độ hoặc đầu ra sau khi áp dụng cách chờ hiện có | CĐ1 ghi các lượt đọc khi đợi build, test và benchmark trong C1/C2. AĐ7 ghi các lượt đọc Bash trong A2. Trên một bước tương đương, lưu cấu hình chờ đã dùng, sự kiện hoặc trạng thái nhận được và các lượt đọc vẫn cần, kèm bước và job. Với Claude, đối chiếu việc thu kết quả theo sự kiện của đúng job `b74xve5jv`. [CĐ1 và AĐ7](baseline.md#đối-chiếu-cơ-chế) · [AĐ8](baseline.md#ađ8--chờ-theo-sự-kiện-cho-b74xve5jv) |
| Kết quả bước shell thuộc đúng lượt và bản dựng | CĐ5 ghi Codex gọi benchmark trực tiếp và đọc phiên shell `86066` trong C2. Để xác minh bước shell tự chờ, lưu YAML đã áp dụng, nhật ký bắt đầu và kết thúc bước, mã thoát và kết quả benchmark đối chiếu theo hash bản dựng. [Ca Codex](baseline.md#ca-codex-spec-009) · [CĐ5](baseline.md#đối-chiếu-cơ-chế) |
| Có thể nối lại đúng lượt hoặc xác nhận kết thúc đúng job | CĐ6 ghi C2 đọc lại tiến độ rồi chạy benchmark. Lưu checkpoint trước gián đoạn, mã lượt, bước, lần thử và dấu vết resume, kèm căn cứ cho biết đầu ra được dùng lại hay tạo từ lần chạy mới. AĐ2 và AĐ6 ghi job `bafomexxu` và các lượt khởi tạo Monitor ở A1. Cần bản ghi nối lại đúng job hoặc tín hiệu kết thúc gắn với job đó, cùng đầu ra hoặc mã thoát tương ứng. [Ca Claude](baseline.md#ca-claude-t245t246) · [CĐ6, AĐ2 và AĐ6](baseline.md#đối-chiếu-cơ-chế) |
| Người tiếp nhận truy được kết quả đã xác minh và việc còn mở | AĐ4 ghi tiến độ và hồ sơ bàn giao T245–T246. Dùng mã lượt và bước để gắn checkpoint, kết quả gate và mục còn mở với người tiếp nhận. Kiểm tra riêng phép đo lại SC-007 trên máy rảnh, nghiệm thu trình duyệt và rà nội dung. [AĐ4](baseline.md#đối-chiếu-cơ-chế) · [Bàn giao](#gate-trượt-và-bàn-giao) |

Các khoảng thời gian theo đồng hồ bao gồm nhiều hoạt động. Token điều phối và thời gian thao tác tay chưa đo được, nên quyết định xem xét dựa vào dấu vết công việc còn lặp và khả năng truy kết quả hoặc bàn giao. [Giới hạn của baseline](baseline.md#giới-hạn-của-phép-đo-và-kết-quả-quan-sát)

Người phụ trách dự án quyết định có phê duyệt thử nghiệm hay không và giữ quyền duyệt tại các điểm duyệt spec/plan, trước merge, deploy hoặc xóa. Chạy song song, hỗ trợ nhiều kit, phụ thuộc giữa các tác vụ và dashboard thuộc lộ trình sau thử nghiệm. [Quyền thực thi và điểm phê duyệt](#quyền-thực-thi-và-điểm-phê-duyệt) · [Ý tưởng và lộ trình](../../idea.txt)
