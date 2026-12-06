# Đặc tả 006 – Quản lý đặc tả và vòng lặp thực thi trong wsx

**Nhánh làm việc** `master` tại thời điểm lập tài liệu  
**Ngày tạo** 2026-12-06  
**Trạng thái** Bản nháp chờ duyệt  
**Đầu vào** Quản lý danh sách task/spec, lập kế hoạch và theo dõi vòng lặp trực quan, chạy/dừng/tiếp tục theo spec.

## Kịch bản người dùng và nghiệm thu

### P1 – Quản lý các spec và tác vụ trong một danh sách

Người vận hành muốn mở bảng wsx để biết cần làm spec nào, mỗi spec có những tác vụ và lượt chạy nào, và lượt nào cần xử lý. Trong tài liệu này, **spec** là đặc tả của một tính năng, có thể được đưa vào danh sách ngay từ khi mới có vị trí dự kiến.

**Kiểm tra độc lập** Dùng hai spec trùng tên ở hai workspace và một spec mới có hai tác vụ, trong đó có một tác vụ đã có lượt chạy.

1. Khi người vận hành thêm spec có sẵn hoặc khai báo vị trí cho spec mới, rồi liên kết tác vụ đã chuẩn bị, bảng hiển thị tên, vị trí hoặc ngữ cảnh, tác vụ và trạng thái đã xác nhận của các lượt liên quan. Có thể tìm theo tên hoặc mã, lọc theo trạng thái lượt và mở tài liệu nguồn nếu có.
2. Khi đổi tên hiển thị của spec hoặc tác vụ, hoặc cập nhật liên kết tác vụ, người vận hành vẫn mở được các lượt đã tạo với đúng đầu vào và mã gốc. Khi hai mục trùng tên, bảng cung cấp đủ ngữ cảnh để chọn đúng mục.
3. Khi lưu trữ một mục khỏi danh sách làm việc, người vận hành có thể tìm mục trong danh sách đã lưu trữ và khôi phục. Nếu mục còn lượt chưa kết thúc theo phạm vi của thao tác lưu trữ, bảng nêu mã lượt cần xử lý trước.

### P1 – Lập kế hoạch và theo dõi vòng lặp

Người vận hành muốn biết quy trình dự kiến sẽ làm gì trước khi gửi chạy và mỗi lần đánh giá đã dẫn đến quyết định nào. Người phụ trách cần mở đúng kế hoạch và bằng chứng để duyệt hoặc xử lý bàn giao.

**Kiểm tra độc lập** Chuẩn bị một tác vụ có giới hạn hợp lệ. Dùng dữ liệu mẫu có một gate trượt rồi đạt sau khi thử lại, một bản kế hoạch chờ duyệt, và một lượt phải bàn giao.

1. Trước khi chạy, người vận hành lập và lưu kế hoạch thực thi cho spec và tác vụ đã chọn. Bản xem trước hiển thị phạm vi, thứ tự các bước, các kết quả kiểm tra có thể dẫn tới thử lại hoặc bàn giao, các điểm duyệt và giới hạn. Bảng chỉ rõ điều kiện còn thiếu nếu chưa thể chạy.
2. Trong khi chạy, bước lập kế hoạch của Spec Kit tạo đầu ra từ bản đặc tả đã duyệt. Bảng cho phép mở kế hoạch và xem bản nào đang chờ duyệt, đã được duyệt hoặc hết hiệu lực theo runner.
3. Khi một lần thử trượt gate và runner thử lại, sơ đồ cho thấy đường quay về cùng bước, số lần thử, kết quả, phản hồi dùng để sửa và quyết định của runner. Gate là điểm kiểm tra điều kiện để quyết định bước tiếp theo. Người dùng có thể mở bằng chứng của lần thử tương ứng. Khi đạt hoặc bàn giao, sơ đồ chỉ rõ vị trí và lý do kết thúc vòng lặp.

### P1 – Chạy, dừng và tiếp tục từ đúng spec

Người vận hành muốn điều khiển đúng lượt đang quan tâm từ trang spec và giữ phần tiến độ đã xác minh khi quay lại.

**Kiểm tra độc lập** Dùng hai spec có lượt chạy riêng, một spec có thêm một lượt chờ khởi chạy. Dừng và tiếp tục một lượt trong khi theo dõi các lượt còn lại.

1. Từ spec, khi chọn tác vụ đã chuẩn bị và bấm **Chạy**, người vận hành nhận mã lượt, thấy trạng thái khởi chạy hoặc lý do chờ, và mở đúng lượt đó. Nếu có nhiều lượt trong cùng spec, **Dừng** và **Tiếp tục** luôn hiển thị đích là mã lượt đã chọn.
2. Khi dừng lượt đang chờ, runner giữ mã lượt và không tự khởi chạy lượt đó. Khi dừng lượt đang thực thi hoặc kiểm tra, bảng báo **Đang dừng** cho tới khi runner xác nhận đã dừng ở mốc an toàn. Khi runner xác nhận, bảng hiển thị **Đã dừng** cùng mốc đã lưu và việc sẽ làm tiếp nếu đủ điều kiện.
3. Khi mở lại bảng và chọn **Tiếp tục**, runner xét mốc đã lưu, quyền và giới hạn rồi tiếp tục cùng mã. Nếu đang hết chỗ, lượt trở lại chờ khởi chạy. Nếu còn điều kiện duyệt, lượt vẫn chờ đúng quyết định. Các lượt khác giữ tiến trình riêng.

### Trường hợp biên

- Tác vụ hoặc spec nguồn bị đổi tên, chuyển vị trí, thiếu hoặc mất quyền truy cập. Bảng báo mục bị lỗi, cho phép cập nhật liên kết cho lượt tương lai và giữ lịch sử mở được trong phạm vi dữ liệu còn truy cập được. Nếu runner chưa xác minh được đầu vào của lượt được chọn, bảng nêu điều kiện cần xử lý trước khi chạy hoặc tiếp tục.
- Nếu công bố một nhóm tài liệu bị gián đoạn, runner đối chiếu từng đầu ra trước khi tiếp tục công bố. Gate và đích duyệt chỉ mở khi nhóm đã công bố và xác minh đầy đủ. Nếu có xung đột, runner giữ tệp xung đột và bằng chứng về phần đã công bố, rồi yêu cầu cấu hình tác vụ có đích mới theo FR-004.
- Hai cửa sổ gửi lại cùng yêu cầu sau khi mất phản hồi, hoặc gửi **Dừng** và **Tiếp tục** gần nhau. Runner chỉ áp dụng yêu cầu mới nếu yêu cầu dựa trên trạng thái còn hiệu lực của đúng lượt. Nếu runner đã tự chuyển bước hoặc đổi đích duyệt kể từ lúc cửa sổ đọc trạng thái, yêu cầu mới dựa trên bản đọc cũ bị từ chối kèm trạng thái hiện hành. Yêu cầu gửi lại trả về kết quả đã ghi nhận hoặc trạng thái hiện hành mà không tạo thêm lượt hay phiên.
- Runner nhận yêu cầu dừng gần lúc phiên hoặc gate hoàn tất, hoặc gần lúc nhận quyết định duyệt. Bảng dùng kết quả đã được runner ghi nhận, nêu rõ nếu lượt đã kết thúc trước khi yêu cầu dừng có hiệu lực và giữ nguyên quyết định đã áp dụng hợp lệ. Khi quyết định chưa có hiệu lực, bước tiếp theo vẫn phải đáp ứng điều kiện duyệt.
- Khi người vận hành yêu cầu tiếp tục trong lúc runner còn xác minh dừng, lượt vẫn **Đang dừng** và bảng yêu cầu đọc lại trạng thái trước khi thử lại. Nếu chạm trần thời gian hoặc chi phí trong lúc chưa xác minh xong, runner bàn giao lượt, giữ slot chưa xác minh và nêu phần bằng chứng còn thiếu.
- Mất kết nối hoặc mở lại VS Code khi đang yêu cầu dừng hoặc tiếp tục. Bảng đánh dấu dữ liệu cũ và thời điểm xác nhận gần nhất nếu có. Khi kết nối lại, bảng đọc trạng thái của đúng lượt và hiển thị yêu cầu đã được runner xác nhận. Trong lúc chưa xác minh được đích và trạng thái, bảng khóa thao tác điều khiển tương ứng.
- Lượt cũ chỉ có một phần lịch sử hoặc chưa liên kết với mục trong danh sách. Người dùng có thể mở bằng mã gốc và gắn tham chiếu vào spec sau khi xác minh đúng ngữ cảnh. Sơ đồ ghi rõ phần thiếu dữ liệu.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** Bảng wsx phải cho phép thêm spec có sẵn hoặc khai báo spec mới, thêm và cập nhật liên kết tới tác vụ đã chuẩn bị theo hợp đồng wsx. Mỗi spec có tên hiển thị, vị trí hiện có hoặc dự kiến trong kho và các tác vụ liên quan. Bảng phải cho phép tìm theo tên hoặc mã, lọc theo trạng thái lượt và mở spec, tác vụ hoặc lượt tương ứng. Nếu một spec có nhiều lượt ở các trạng thái khác nhau, bộ lọc phải chỉ rõ lượt nào khớp.
- **FR-002** Người vận hành phải có thể đổi tên hiển thị và lưu trữ hoặc khôi phục mục spec và tác vụ. Chỉ cho phép lưu trữ khi mọi lượt liên quan đã kết thúc. Lượt đã dừng mà còn có thể tiếp tục được xem là chưa kết thúc. Lưu trữ chỉ thay đổi việc xuất hiện trong danh sách làm việc. Mã lượt, đầu vào đã ghi nhận của lượt, tài liệu nguồn và lịch sử vẫn truy cập được theo quyền hiện hành.
- **FR-003** Người vận hành phải có thể lập, lưu và mở lại kế hoạch thực thi trước khi chạy. Kế hoạch gắn với spec và tác vụ được chọn, hiển thị phạm vi, thứ tự bước, đầu ra và tiêu chí kiểm tra từng bước, điểm duyệt, nhánh thử lại hoặc bàn giao, giới hạn số lần thử lại, thời gian và chi phí. Khi đầu vào đã thay đổi, bảng phải yêu cầu xác nhận kế hoạch cập nhật trước khi gửi chạy. Mỗi lượt lưu tham chiếu tới kế hoạch thực thi đã dùng.
- **FR-004** Kế hoạch thực thi dẫn theo workflow Spec Kit của 003/005 gồm tạo đặc tả → duyệt đặc tả → lập kế hoạch → duyệt kế hoạch → tạo danh sách công việc → triển khai. Bảng phải cho phép mở kế hoạch phát triển được tạo ở bước lập kế hoạch, hiển thị bản có hiệu lực và dẫn tới thao tác duyệt đúng phiên bản. Khi chạy với spec có sẵn, bảng phải chỉ rõ đầu vào nào sẽ được dùng và đích nào sẽ nhận đầu ra. Runner phải kiểm tra xung đột đích khi lập kế hoạch và ngay trước khi ghi. Tệp nguồn tại đúng đích được dùng khi khớp bản nguồn đã xác minh. Bản sửa đầu ra được ghi khi có bằng chứng bản sửa thuộc đúng lượt. Với xung đột còn lại, runner phải chặn ghi, báo đích xung đột và yêu cầu chọn cấu hình tác vụ có đích mới rồi lập và xác nhận lại kế hoạch.
- **FR-005** Bảng phải thể hiện luồng bước và đường thử lại bằng sơ đồ, kèm nhãn chữ để phân biệt luồng dự kiến và nhánh đã diễn ra. Người dùng có thể đi từ spec → tác vụ → lượt → bước → lần thử hoặc lần kiểm tra. Mỗi nhánh đã diễn ra phải chỉ rõ kết quả gate, quyết định, lý do và bằng chứng đã lưu nếu có. Kiểm tra lại gate hoặc duyệt bản sửa đổi có lịch sử riêng theo 005 và giữ nguyên số lần thử AI nếu runner chưa mở phiên mới.
- **FR-006** Runner phải quyết định chuyển bước hoặc hoàn tất khi các điều kiện đã đạt, thử lại cùng bước khi đủ điều kiện, hoặc bàn giao có lý do khi lỗi lặp y hệt, chạm trần thời gian hoặc chi phí, cần thử lại nhưng đã hết lượt thử, hay thiếu bằng chứng an toàn. Phiên thử lại nhận phản hồi từ gate của lần trước và tham chiếu bằng chứng. Gate được quản lý độc lập với phiên tạo đầu ra. Điều kiện thử lại, thời điểm áp giới hạn, quyền và các điểm duyệt áp dụng theo 003 và hiến chương.
- **FR-007** Nút **Chạy** trong spec phải dùng đúng tác vụ, kế hoạch và môi trường đã chọn, trả về mã lượt và chuyển đến chi tiết lượt. Khi hết số phiên theo `max_sessions`, runner lưu lượt chờ và tự khởi chạy khi có chỗ và đủ điều kiện. Các lượt riêng, kể cả khi cùng spec hoặc tác vụ, tiếp tục dùng worktree riêng khi chạy song song và tuân thủ giới hạn chung theo 005. Worktree là thư mục làm việc Git riêng của lượt.
- **FR-008** **Dừng** áp dụng cho lượt đã chọn đang chờ khởi chạy, đang thực hiện, đang kiểm tra hoặc chờ duyệt. Từ lúc runner chấp nhận yêu cầu, runner phải ngăn lượt mở phiên mới hoặc chuyển bước. Runner phải lưu yêu cầu, xác minh công việc đang diễn ra đã kết thúc hoặc dừng an toàn và lưu mốc phục hồi. Bảng chỉ hiển thị **Đã dừng** khi runner xác nhận các điều kiện này. Nếu thiếu bằng chứng dừng an toàn, runner bàn giao với lý do tương ứng theo 003. Khi lượt đã kết thúc trước lúc yêu cầu có hiệu lực, bảng hiển thị kết quả cuối đã xác nhận.
- **FR-009** **Tiếp tục** phải dùng lại mã lượt, mốc đã lưu, bằng chứng, các điểm duyệt và mức giới hạn đã dùng. Thời gian ở trạng thái **Đã dừng** được loại khỏi thời gian điều phối đã dùng. Runner phải kiểm tra quyền, đầu vào, điều kiện thực thi an toàn, khả năng cấp phiên và ngân sách còn lại trước khi tiếp tục. Nếu hết chỗ, runner đưa cùng lượt trở lại hàng chờ. Nếu còn điểm duyệt, bảng đưa người dùng về đúng bản cần duyệt. Nếu đã bàn giao vì thiếu bằng chứng, chỉ người phụ trách có thể yêu cầu tiếp tục sau khi bổ sung bằng chứng theo 003. Nếu bước tiếp theo vẫn bị chặn, bảng nêu lý do và việc cần xử lý.
- **FR-010** Runner là nguồn xác nhận trạng thái và kết quả điều khiển. Yêu cầu phải gắn với đúng workspace, môi trường, thư mục trạng thái và mã lượt. Việc gửi lại cùng yêu cầu không tạo thêm lượt hoặc phiên. Với hai cửa sổ cùng điều khiển, yêu cầu đã lỗi thời phải nhận trạng thái hiện hành và lý do không áp dụng. Khi chưa xác minh được trạng thái, bảng phải ghi nhận dữ liệu cũ hoặc chưa xác định theo 005 và khóa thao tác phụ thuộc vào trạng thái đó.
- **FR-011** Bảng wsx phải có ba khung. **Cài đặt** dùng cho thiết lập kết nối lần đầu trên workspace và host hiện tại, kiểm tra kết nối và đổi thiết lập theo yêu cầu. Bảng dùng lại kết nối đã lưu khi mở lại workspace. **Vận hành** dùng cho danh mục, kế hoạch, chạy, điều khiển và theo dõi lượt được chọn. **Lịch sử vận hành** luôn truy cập được khi đang theo dõi một lượt, cho phép mở lại lượt đã mở hoặc tra lượt theo mã trong kho đang kết nối. Khi mở từ lịch sử, bảng đưa người dùng về đúng lượt trong **Vận hành** để xem trạng thái và bằng chứng theo quyền hiện hành.

### Dữ liệu chính

- **Mục spec** Có tên, ngữ cảnh kho, tham chiếu đến đặc tả hiện có hoặc vị trí dự kiến, các tác vụ liên quan và trạng thái lưu trữ.
- **Mục tác vụ** Tham chiếu đến đầu vào đã chuẩn bị cho runner, thuộc danh sách của spec và liên kết được với các lượt đã chạy.
- **Kế hoạch thực thi** Gắn với đúng spec và tác vụ, có phạm vi, các bước, nhánh xử lý, điểm duyệt và giới hạn. Kế hoạch phát triển là đầu ra của bước lập kế hoạch Spec Kit, có phiên bản và trạng thái duyệt riêng.
- **Lượt và mốc đã lưu** Có mã lượt, đầu vào đã dùng, trạng thái, vị trí, giới hạn đã sử dụng và yêu cầu điều khiển đã được runner ghi nhận.
- **Lần thử và kết quả đánh giá** Gắn với đúng bước và lượt, gồm kết luận gate, phản hồi, bằng chứng, quyết định và lý do.

## Tiêu chí thành công

### Kết quả đo được

- **SC-001** Ít nhất 4/5 người thử, với hai workspace và dữ liệu mẫu đã chuẩn bị, tìm và mở được đúng spec, tác vụ và lượt có tên trùng trong 30 giây. Kiểm tra thêm bốn ca gồm đổi tên hiển thị của spec và tác vụ, cập nhật liên kết, lưu trữ rồi khôi phục mục đã kết thúc, và chặn lưu trữ khi còn lượt có thể tiếp tục. Cả bốn ca giữ truy vết đến đúng đầu vào và mã lượt.
- **SC-002** Với tác vụ hợp lệ và tác vụ có đầu vào thay đổi sau khi lưu kế hoạch, người nghiệm thu mở lại được bản kế hoạch, chỉ ra thứ tự bước, điểm duyệt và các giới hạn. Ca thứ hai yêu cầu xác nhận bản cập nhật trước khi chạy. Trong ba ca xung đột đích gồm có sẵn khi lập kế hoạch, phát sinh trước kiểm tra công bố cuối và phát sinh giữa kiểm tra và ghi, runner báo đúng đích và ghi đè tệp xung đột 0 lần. Ca gián đoạn sau khi công bố một phần nhóm tài liệu phải giữ được bằng chứng, chỉ mở gate sau khi nhóm hoàn tất, hoặc bàn giao nếu còn xung đột hay thiếu bằng chứng. Cấu hình có đích thay thế chạy thành công sau khi lập và xác nhận kế hoạch mới.
- **SC-003** Trong bốn ca gồm gate đạt, thử lại sau khi gate trượt, kiểm tra bản sửa đổi và bàn giao, người nghiệm thu truy được từ sơ đồ đến đúng bước, kết quả, quyết định và bằng chứng đã lưu. Số lần thử AI khớp số phiên đã mở trong cả bốn ca. Ở ca bản kế hoạch sửa đổi, chỉ bản có hiệu lực mới được đưa ra để duyệt.
- **SC-004** Trong bốn ca dừng gồm chờ khởi chạy, có phiên đang chạy, đang kiểm tra và chờ duyệt, runner mở 0 phiên mới và chuyển 0 bước trong khoảng từ khi chấp nhận dừng đến khi chấp nhận tiếp tục. Trong từng ca xác nhận dừng an toàn, tiếp tục giữ đúng mã lượt, mốc, các mức giới hạn đã dùng và điều kiện duyệt. Thời gian ở trạng thái **Đã dừng** không làm tăng thời gian điều phối đã dùng. Một lượt ở spec khác tiếp tục theo lịch của chính lượt đó. Ca thiếu bằng chứng dừng an toàn hiển thị bàn giao thay cho xác nhận đã dừng.
- Trong SC-004, yêu cầu tiếp tục đến khi còn **Đang dừng** phải giữ nguyên yêu cầu dừng, trạng thái và slot. Khi chạm trần trong lúc thiếu bằng chứng, lượt phải hiển thị bàn giao, với 0 lần trả slot trước khi xác minh phiên đã kết thúc hoặc chưa từng mở.
- **SC-005** Trong năm nhóm ca gồm chạy khi hết chỗ, tiếp tục khi hết chỗ, gửi lại cùng yêu cầu sau mất phản hồi, điều khiển đồng thời từ hai cửa sổ và mở lại một lượt cũ, người nghiệm thu xác định được đúng đích và trạng thái. Trong nhóm ca hai cửa sổ, cả yêu cầu mới dựa trên bản đọc trước khi runner tự chuyển bước và yêu cầu mới dựa trên bản đọc trước khi đổi đích duyệt đều bị từ chối kèm trạng thái hiện hành. Không có lượt trùng từ yêu cầu chạy gửi lại hoặc phiên trùng từ yêu cầu tiếp tục. Lượt chờ giữ mã và chỉ được mở phiên khi đủ điều kiện.
- **SC-006** Trên workspace mới, người nghiệm thu thiết lập thành công một lần. Sau khi mở lại đúng workspace và host, người nghiệm thu chạy được tác vụ bằng kết nối đã lưu mà không qua lại trình thiết lập. Khi đang theo dõi lượt thứ hai, mở được lượt thứ nhất từ **Lịch sử vận hành**, đối chiếu đúng mã và kho trong **Vận hành**, rồi tra được một lượt theo mã trong kho đang kết nối. Hủy thao tác đổi thiết lập phải giữ kết nối đã lưu.

## Giả định và phạm vi

- Tính năng nằm trong bảng wsx của VS Code Desktop, kế thừa môi trường, quyền và cơ chế duyệt của 003–005. Quản lý danh sách gồm quản lý mục và liên kết tới dữ liệu của repo. Soạn nội dung spec, tác vụ và kế hoạch phát triển tiếp tục theo quy trình Spec Kit.
- **Dừng** là tạm dừng có thể tiếp tục tại mốc an toàn. Mỗi thao tác điều khiển áp dụng cho một lượt đã xác định trong spec. Chạy cả danh sách tác vụ bằng một lệnh, tự suy ra thứ tự phụ thuộc giữa các tác vụ và tự merge, deploy hoặc xóa nằm ngoài phạm vi 006.
- Kế hoạch thực thi trước khi chạy là bản xem trước có thể lưu của quy trình và chính sách áp dụng. Kế hoạch phát triển của Spec Kit vẫn được tạo và duyệt trong lượt. Phạm vi 006 dùng luồng Spec Kit hiện có. Trình biên tập workflow tùy ý và tự chọn nhiều agent nằm ngoài phạm vi.
- Nghiệm thu chức năng dùng dữ liệu mẫu có trạng thái và bằng chứng đại diện. Điều kiện thực thi tác vụ thật áp dụng theo 003–005.

### Đối chiếu với `loop_engineering.md`

| Nội dung tham chiếu | Áp dụng trong 006 |
| --- | --- |
| Mục 1–3 đề cập điểm kiểm soát theo sự kiện và vòng lặp theo phản hồi. | Sơ đồ thể hiện mỗi gate đã đánh giá và nhánh do runner quyết định. Nút **Dừng** là yêu cầu điều khiển một lượt, còn `Stop` Hook trong tài liệu là một sự kiện kiểm tra khi agent muốn kết thúc phiên. |
| Mục 4 mô tả chu trình thực hiện, đánh giá, sửa và kiểm tra lại. | Phiên tạo đầu ra và gate đánh giá có trách nhiệm riêng. Phản hồi và bằng chứng liên kết với lần thử; runner quyết định chuyển bước, thử lại, hoàn tất hoặc bàn giao. |
| Mục 6 đề xuất giới hạn và điều kiện bàn giao hoặc phê duyệt. | Dùng chính sách runner 003 và hiến chương cho số lần thử lại, thời gian, chi phí, lỗi lặp và quyền duyệt. Giới hạn cụ thể thuộc cấu hình tác vụ và hồ sơ áp dụng. |

[Loop Engineering](../../loop_engineering.md) · [Hiến chương wsx](../../.specify/memory/constitution.md) · [Runner tuần tự 003](../003-wsx-sequential-runner/spec.md) · [Extension 004](../004-wsx-extension/spec.md) · [Điều hướng workflow 005](../005-wsx-workflow-navigation/spec.md)
