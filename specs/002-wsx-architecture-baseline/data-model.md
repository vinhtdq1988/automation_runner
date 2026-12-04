# Mô hình dữ liệu cho tài liệu wsx

Các trường dưới đây mô tả thông tin cần có để đọc kiến trúc, đối chiếu baseline và lần theo quyết định. Định dạng tệp và tên trường của runner sẽ được chọn khi có quyết định triển khai.

## Tác vụ, bước và lượt chạy

| Thực thể | Thông tin cần ghi | Quan hệ và kiểm tra |
| --- | --- | --- |
| Tác vụ | Mã, phạm vi, kit và adapter áp dụng, giới hạn thử lại/thời gian/chi phí, người phụ trách | Một tác vụ có một hay nhiều lượt chạy. Nếu thiết kế mở rộng có phụ thuộc, mỗi tác vụ tiền đề phải đạt gate và được merge vào nhánh cơ sở trước khi mở phiên cho tác vụ sau. |
| Bước | Mã, vị trí trong luồng, vai trò thực hiện, cách gọi, đầu ra mong đợi và tiêu chí gate áp dụng | Một lượt chạy có các bước theo adapter. Mỗi lần thử chỉ thuộc một bước. Gate duyệt spec/plan, kiểm tra kỹ thuật và quyền duyệt merge/deploy/xóa có phạm vi riêng. |
| Lượt chạy | Mã lượt, mã tác vụ, bước hiện tại, trạng thái, phần giới hạn đã dùng, vị trí trạng thái đã lưu, nhật ký và đầu ra | Mã lượt truy được từ các lần thử và bàn giao. Khi tiếp tục, dùng tiến độ và mức tiêu thụ đã lưu của tác vụ. |
| Lần thử | Mã lần thử, lượt và bước, phiên hoặc job nếu có, dấu hiệu tiến độ, mốc bắt đầu/kết thúc có căn cứ, tham chiếu đầu ra, kết quả gate | Có thể có nhiều lần thử cho một bước. Khi nghi treo, lưu mốc tiến độ cuối, tín hiệu trạng thái của phiên hoặc job và căn cứ cho quyết định tiếp theo. Khi xác minh kết quả, đối chiếu mã lần thử, phạm vi và định danh của đầu ra. |
| Kết quả gate | Tham chiếu gate, phạm vi, kết luận đạt/trượt/chưa xác minh, bằng chứng, dấu vết so sánh với lỗi đã ghi và lỗi đã lọc khi trượt | Mỗi kết quả áp dụng cho lần thử và đầu ra xác định. Runner lọc nhật ký lỗi để mở phiên mới khi đủ điều kiện thử lại. Lưu kết quả trước khi bắt đầu bước kế tiếp. Script của gate nằm ngoài worktree và agent không có quyền sửa. |
| Bàn giao | Mã lượt và bước, lần thử hoặc job, lý do dừng, kết quả đã xác minh, việc còn mở, rủi ro khi chạy lại, người tiếp nhận và việc cần duyệt | Một bàn giao trỏ tới trạng thái đã lưu của lượt. Kết quả còn thiếu giữ trạng thái “chưa xác minh” và có căn cứ cần bổ sung. |

## Chuyển trạng thái dự kiến

| Điều kiện | Quyết định và vai trò | Dữ liệu cần lưu |
| --- | --- | --- |
| Tác vụ được nhận và đủ điều kiện bắt đầu | Runner chọn bước theo adapter, mở phiên khi cần suy luận và theo dõi tiến độ. | Mã lượt, mã bước, giới hạn và mã lần thử hoặc job. |
| Phiên kết thúc, gate đạt | Runner xác minh và lưu kết quả, sau đó chọn bước kế tiếp hoặc hoàn tất. Việc cần duyệt chờ người phụ trách. | Phạm vi gate, bằng chứng và checkpoint, tức mốc trạng thái đã lưu. |
| Gate trượt, lỗi chưa lặp y hệt và còn trong mọi giới hạn | Runner lọc nhật ký lỗi rồi mở phiên AI mới cho cùng bước. | Kết quả trượt, căn cứ so sánh lỗi, lần thử mới và mức giới hạn đã dùng. |
| Gate trượt vì lỗi lặp y hệt hoặc tác vụ chạm bất kỳ giới hạn nào | Runner dừng và bàn giao cho người phụ trách. Lỗi lặp y hệt vẫn dẫn đến bàn giao khi tác vụ còn trong mọi giới hạn. | Lý do, bằng chứng lỗi hoặc giới hạn đã chạm, việc còn mở và người tiếp nhận. |
| Phiên có dấu hiệu treo khi tác vụ còn trong mọi giới hạn | Runner chờ tiếp nếu có căn cứ job còn tiến triển hoặc đang chờ hợp lệ. Runner chạy gate sau khi xác nhận phiên đã kết thúc hoặc đã dừng an toàn theo quyền hiện có. Nếu gate trượt, runner chỉ thử lại theo quy tắc xử lý gate và khi việc chạy lại an toàn. Khi thiếu căn cứ để chờ hoặc thử lại an toàn, runner bàn giao. | Mã lần thử hoặc job, mốc tiến độ cuối, tín hiệu quan sát, phần giới hạn đã dùng và căn cứ cho quyết định. |
| Lượt chạy bị gián đoạn | Runner đối chiếu checkpoint với lần thử và bằng chứng. Nếu xác minh gate đã đạt thì lưu căn cứ và tiếp tục. Nếu xác minh đúng job còn chạy thì chờ tiếp. Nếu cần chạy lại gate, xác minh việc chạy lại an toàn và còn giới hạn. Các trường hợp còn nghi ngờ hoặc đã hết giới hạn chuyển sang bàn giao. | Định danh và bằng chứng đã đối chiếu, quyết định phục hồi và phần chưa xác minh. |

## Ca và quan sát baseline

| Thực thể | Thông tin cần ghi | Quan hệ và kiểm tra |
| --- | --- | --- |
| Ca lịch sử | Mã ca, spec/phase/task, nguồn, phạm vi bắt đầu và kết thúc | Một ca có một hay nhiều lượt quan sát. Các phạm vi có thể là lượt implement, đoạn Phase 7 hoặc công việc cụ thể trong phiên. |
| Quan sát | Mã nguồn và vị trí, lượt hoặc job nếu biết, thời điểm hoặc thứ tự, loại hoạt động, trạng thái, phạm vi, mức xác minh | Mỗi quan sát thuộc một ca. Giữ từng kết quả công cụ, checkbox và báo cáo phiên với mức xác minh riêng. Tín hiệu thiếu căn cứ giữ nhãn “chưa xác minh”. |
| Phép đo | Chỉ số, giá trị, đơn vị, công cụ, phạm vi, cách đếm hoặc mốc đầu/cuối và nguồn | Mỗi phép đo dẫn về một hay nhiều quan sát. Giữ riêng đơn vị đếm có thể chồng lấn. Thiếu mốc, mẫu số hoặc dữ liệu phân bổ thì ghi “chưa đo được” và nêu dữ liệu cần bổ sung. |
| Đối chiếu cơ chế | Hoạt động quan sát, cơ chế được áp dụng hoặc gợi ý, điều kiện áp dụng, mức đáp ứng, bằng chứng hiện có và bằng chứng còn thiếu | Liên kết quan sát với một nhận định “đã đáp ứng”, “còn thiếu” hoặc “chưa đủ bằng chứng”. Với AĐ8, nối phép đếm lệnh bị chặn đến cơ chế được gợi ý và ghi rõ dấu vết sự kiện cùng kết quả của đúng job cần để xác minh. Khoảng trống có thể dẫn sang điều kiện xem xét thử nghiệm. |

[Đặc tả](spec.md) · [Hiến chương](../../.specify/memory/constitution.md) · [Phương pháp đối chiếu nguồn](../001-doi-chieu-spec-kit/report.md#quy-ước-đọc-và-đối-chiếu)
