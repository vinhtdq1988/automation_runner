# Đặc tả tính năng — Runner wsx tuần tự

**Nhánh tính năng** — Chưa thiết lập  
**Ngày tạo** — 2026-12-04  
**Trạng thái** — Bản nháp  
**Đầu vào** — “Implement theo architect ở spec 002”

## Clarifications

### Session 2026-12-04

- Q: Nếu một lượt được phép thử lại một lần, runner có được chờ lần thử lại đó kết thúc và kiểm tra kết quả không? → A: Có. Giới hạn thử lại áp dụng khi mở phiên thử lại. Runner được chờ phiên thử lại cuối và kiểm tra kết quả trong giới hạn thời gian và chi phí. Nếu cần thử lại thêm, runner bàn giao.
- Q: Runner có được mở phiên AI nếu chỉ biết chi phí của phiên sau khi phiên kết thúc không? → A: Chỉ được mở phiên trong trường hợp đó nếu môi trường thực thi bảo đảm trần chi phí của phiên nằm trong ngân sách còn lại. Runner bàn giao trước khi mở phiên nếu thiếu cả khả năng theo dõi chi phí trong lúc chạy và trần chi phí được bảo đảm.
- Q: Thời gian runner bị tắt hoặc gián đoạn có tính vào giới hạn thời gian của lượt chạy không? → A: Bộ đếm thời gian tạm dừng khi runner bị gián đoạn. Runner tiếp tục từ mức thời gian đã xác minh được khi khôi phục.
- Q: Sau khi runner bàn giao vì thiếu bằng chứng, người phụ trách có thể bổ sung bằng chứng và yêu cầu tiếp tục cùng lượt không? → A: Có. Người phụ trách phải yêu cầu tiếp tục, runner phải xác minh bằng chứng và điều kiện an toàn, và hành động kế tiếp phải nằm trong các giới hạn áp dụng. Mã lượt và các mức đã dùng được giữ lại.
- Q: Nếu hai lần chạy gate báo cùng lỗi nhưng nhật ký khác nhau ở thời điểm hoặc mã phiên, runner có xem đó là lỗi lặp y hệt không? → A: Chỉ xem là lỗi lặp y hệt khi hai đoạn bằng chứng khớp nguyên văn. Nếu thời điểm hoặc mã phiên xuất hiện trong đoạn bằng chứng, các giá trị đó cũng phải khớp.

## Kịch bản người dùng và nghiệm thu

### Kịch bản 1 — Điều phối một tác vụ Spec Kit (P1)

Người vận hành giao một tác vụ cho wsx và theo dõi tiến độ qua các bước tạo đặc tả, lập kế hoạch, tạo danh sách công việc và triển khai. Người phụ trách duyệt đúng phiên bản đặc tả và kế hoạch tại hai điểm duyệt.

**Lý do ưu tiên** — Người vận hành có thể giao việc chờ phiên và kiểm tra đầu ra cho runner mà vẫn giữ các điểm duyệt hiện hành.  
**Nghiệm thu độc lập** — Chạy một tác vụ mẫu với bốn phiên và kiểm tra tiến độ ở cả hai điểm duyệt.

1. **Cho trước** một tác vụ có phạm vi và các giới hạn hợp lệ, **khi** đầu ra của một phiên vượt qua gate kỹ thuật, **thì** runner lưu kết quả cho đúng lần thử trước khi sang bước kế tiếp, chờ duyệt hoặc báo hoàn tất.
2. **Cho trước** một đặc tả hoặc kế hoạch đang chờ duyệt, **khi** người phụ trách duyệt đúng bản đang chờ, **thì** runner ghi quyết định và mở bước tiếp theo. Nếu người phụ trách từ chối, runner kết thúc lượt và ghi nhận lý do nếu có.
3. **Cho trước** một phiên đang chạy, **khi** phiên kết thúc có bằng chứng gắn với đúng lần thử, **thì** runner tự thu đầu ra và kiểm tra mà không cần người vận hành yêu cầu đọc lại.
4. **Cho trước** một tác vụ khai báo phụ thuộc vào tác vụ khác, **khi** người vận hành gửi tác vụ, **thì** runner báo lý do từ chối và không mở phiên AI.
5. **Cho trước** đặc tả hoặc bộ đầu ra kế hoạch đã được duyệt, **khi** bản trong vùng làm việc bị sửa trước bước kế tiếp, **thì** bước đó chỉ dùng nội dung đã duyệt. Nếu không xác minh được nội dung đã duyệt, runner bàn giao trước khi mở phiên.
6. **Cho trước** một bản đang chờ duyệt, **khi** người phụ trách gửi bản sửa đổi hợp lệ để kiểm tra lại, **thì** runner thu hồi điểm duyệt cũ. Gate đạt mở điểm duyệt mới cho bản sửa đổi. Gate trượt giữ lượt ở bước duyệt để người phụ trách nộp bản khác. Gate chưa xác minh dẫn đến bàn giao. Cả ba kết quả đều không tự mở phiên AI.
7. **Cho trước** agent có quyền ghi trong vùng được giao nhưng chưa có phê duyệt riêng cho thao tác xóa, **khi** agent cố xóa một tệp đã có trong vùng đó, **thì** thao tác bị chặn ngay và tệp vẫn còn.

### Kịch bản 2 — Xử lý lỗi, phiên treo và giới hạn (P1)

Người vận hành muốn wsx tự thử lại phần việc có thể chạy lại an toàn và bàn giao cho người phụ trách khi gặp lỗi lặp, chạm giới hạn hoặc thiếu căn cứ xử lý.

**Lý do ưu tiên** — Mỗi lượt cần kết thúc hoặc có người tiếp nhận khi không còn đủ điều kiện tự chạy.  
**Nghiệm thu độc lập** — Mô phỏng lỗi mới, lỗi lặp, phiên mất tiến độ và từng loại giới hạn, rồi kiểm tra quyết định và bằng chứng.

1. **Cho trước** một gate trượt vì lỗi mới, lần thử cũ đã dừng an toàn và tác vụ vẫn còn trong mọi giới hạn, **khi** có căn cứ chạy lại, **thì** runner mở một phiên mới cho cùng bước và cung cấp phần chẩn đoán liên quan có thể truy về nhật ký gốc.
2. **Cho trước** lỗi gate lặp y hệt ở cùng bước, tác vụ cần thử lại nhưng đã hết lượt thử lại, hoặc tác vụ chạm giới hạn thời gian hay chi phí, **khi** runner xác nhận điều kiện dừng, **thì** runner ngừng điều phối và lưu bàn giao cho người phụ trách.
3. **Cho trước** một phiên có dấu hiệu treo, **khi** runner đánh giá tiến độ, trạng thái phiên và mức tiêu thụ, **thì** runner ghi căn cứ để tiếp tục chờ, thử lại an toàn hoặc bàn giao. Nếu trạng thái dừng của phiên chưa được xác nhận, bàn giao ghi rõ định danh và trạng thái quan sát được.
4. **Cho trước** một phiên treo đã được xác nhận dừng an toàn, **khi** gate xác minh thiếu đầu ra bắt buộc, **thì** gate ghi kết luận trượt. Runner chỉ thử lại cùng bước nếu đủ điều kiện thử lại. Nếu gate chưa xác minh được đầu ra có thiếu hay không, runner bàn giao và ghi bằng chứng cần bổ sung.

### Kịch bản 3 — Tiếp tục một lượt bị gián đoạn (P1)

Người vận hành muốn tiếp tục đúng lượt chạy đã lưu và biết kết quả nào có thể dùng lại.

**Lý do ưu tiên** — Khôi phục đúng lần thử giúp tránh chạy trùng và chấp nhận nhầm kết quả.  
**Nghiệm thu độc lập** — Gián đoạn tác vụ mẫu trước và sau gate, rồi đối chiếu lịch sử khi tiếp tục cùng lượt.

1. **Cho trước** kết quả gate đã xác minh cho đúng lần thử và đúng đầu ra, **khi** người vận hành yêu cầu tiếp tục, **thì** runner dùng kết quả đó và áp dụng quyết định tương ứng với mức tiêu thụ đã ghi nhận.
2. **Cho trước** phiên còn hoạt động và xác minh được định danh, **khi** tiếp tục cùng lượt, **thì** runner nối theo dõi phiên đó trong giới hạn còn lại.
3. **Cho trước** phiên đã kết thúc hoặc dừng an toàn, đầu ra đúng phạm vi còn truy được và kết quả gate chưa rõ, **khi** việc kiểm tra lại được xác nhận an toàn và tác vụ chưa chạm giới hạn thời gian hoặc chi phí, **thì** runner chạy lại gate và lưu căn cứ. Với bằng chứng không đủ để tiếp tục an toàn, runner bàn giao phần còn chưa xác minh.
4. **Cho trước** runner đã bàn giao vì thiếu bằng chứng, **khi** người phụ trách bổ sung bằng chứng và yêu cầu tiếp tục, **thì** runner chỉ tiếp tục cùng lượt nếu xác minh được bằng chứng và hành động kế tiếp an toàn, đồng thời vẫn nằm trong các giới hạn áp dụng.

### Trường hợp biên

- Quyết định duyệt cho bản cũ hoặc của người chưa được chỉ định không cho phép chuyển bước. Khi điểm duyệt cũ đã bị thu hồi, cả quyết định gửi lại cho bản cũ lẫn quyết định gửi cho bản sửa đổi chưa qua gate đều không có hiệu lực.
- Phiên thoát thành công nhưng thiếu đầu ra, hoặc đầu ra thuộc lần thử khác, không đủ căn cứ để gate đạt. Báo cáo của phiên và dấu tích trong danh sách công việc có thể dùng để tìm bằng chứng.
- Giới hạn thời gian và chi phí vẫn áp dụng khi chờ phiên, gate hoặc người duyệt. Nếu hết lượt thử lại, phiên đã mở vẫn có thể kết thúc và được kiểm tra trong giới hạn thời gian và chi phí. Khi chưa xác định được mức đã dùng sau gián đoạn, runner bàn giao bằng chứng còn thiếu. Thời gian runner bị gián đoạn được loại khỏi mức thời gian đã dùng, kể cả khi phiên AI vẫn hoạt động trong khoảng đó.
- Nếu có nhiều yêu cầu tiếp tục cho cùng một lượt, chỉ một yêu cầu được quyền tiến hành. Các yêu cầu còn lại có thể đọc trạng thái đã lưu.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** — Runner phải nhận phạm vi, người phụ trách và giới hạn thử lại, thời gian, chi phí. Runner phải theo dõi mức đã dùng trên toàn lượt qua các lần thử và lần tiếp tục, kiểm tra giới hạn trước khi mở phiên và trong lúc điều phối, rồi dừng và bàn giao khi chạm giới hạn thời gian hoặc chi phí, hoặc khi cần mở một phiên thử lại mà lượt chạy đã dùng hết số lần thử lại cho phép. Giới hạn thử lại tính số phiên mở thêm trên toàn lượt, ngoài lần thử đầu tiên của mỗi bước. Giới hạn thời gian tính thời gian runner đang điều phối hoặc theo dõi lượt, gồm thời gian chờ phiên, gate hoặc người duyệt. Khi runner bị gián đoạn, bộ đếm thời gian tạm dừng và tiếp tục từ mức đã xác minh được khi khôi phục. Chi phí phát sinh trong lúc gián đoạn vẫn tính vào ngân sách của lượt. Chỉ mở phiên AI khi runner theo dõi được chi phí trong lúc phiên chạy hoặc môi trường thực thi bảo đảm trần chi phí của phiên nằm trong ngân sách còn lại. Nếu thiếu cả hai, runner bàn giao trước khi mở phiên.
- **FR-002** — Runner phải điều phối tuần tự theo khai báo của adapter Spec Kit, theo thứ tự tạo đặc tả → duyệt đặc tả → lập kế hoạch → duyệt kế hoạch → tạo danh sách công việc → triển khai. Adapter phải cung cấp thứ tự bước, vai trò, cách yêu cầu thực hiện, đầu ra mong đợi và điều kiện xác nhận. Quy tắc điều phối dùng chung phải nhận các khai báo này qua hợp đồng adapter.
- **FR-003** — Mỗi phiên AI phải nhận đúng một bước cùng phạm vi, định danh lượt/bước/lần thử, ngữ cảnh và nơi ghi kết quả. Runner phải theo dõi đúng phiên, ghi mốc tiến độ cuối và dấu hiệu treo, xác nhận phiên đã kết thúc hoặc dừng an toàn, rồi đối chiếu định danh và phạm vi đầu ra trước khi đánh giá kết quả.
- **FR-004** — Runner phải chạy gate kỹ thuật sau mỗi phiên và lưu kết luận đạt, trượt hoặc chưa xác minh cùng bằng chứng. Agent chỉ được cấp quyền cần thiết cho bước được giao. Gate phải nằm ngoài vùng làm việc của tác vụ và agent không được có quyền sửa gate hoặc kết quả quyết định do gate tạo. Chỉ kết luận đạt đã lưu mới cho phép chuyển sang bước tiếp theo.
- **FR-005** — Người phụ trách phải có thể duyệt hoặc từ chối đúng phiên bản đặc tả và kế hoạch đang chờ. Runner phải ghi quyết định cùng phiên bản và chỉ chuyển bước khi được duyệt. Từ chối kết thúc lượt. Merge, deploy và xóa đều cần phê duyệt riêng của người phụ trách cho từng thao tác trước khi thực hiện. Phạm vi này không cung cấp luồng thực hiện các thao tác đó. Môi trường thực thi phải chặn thao tác xóa chưa được phê duyệt ngay khi agent yêu cầu, kể cả với tệp có sẵn trong vùng mà agent được quyền ghi.
- **FR-006** — Với gate trượt, runner phải so sánh nguyên văn đoạn bằng chứng lỗi với các đoạn đã lưu của cùng gate ở cùng bước và giữ dấu vết so sánh. Lỗi lặp y hệt khi đoạn bằng chứng khớp nguyên văn, gồm cả thời điểm hoặc mã phiên nếu có trong đoạn đó. Mỗi kết quả so sánh phải dẫn về đoạn bằng chứng gốc và lần thử tương ứng. Runner chỉ được thử lại khi lỗi chưa lặp y hệt, việc chạy lại an toàn, còn lượt thử lại và chưa chạm giới hạn thời gian hoặc chi phí. Phiên mới nhận chẩn đoán liên quan cùng tham chiếu nhật ký gốc. Khi thiếu căn cứ, lỗi lặp, cần thử lại nhưng đã hết lượt thử lại, hoặc chạm giới hạn thời gian hay chi phí, runner phải bàn giao.
- **FR-007** — Runner phải lưu mốc trạng thái của lượt, gọi là checkpoint, trước khi mở mỗi lần thử và sau khi ghi nhận phiên, kết quả gate hoặc quyết định duyệt. Khi tiếp tục, runner phải đối chiếu checkpoint với dấu vết mới để dùng lại kết quả đã xác minh, nối theo dõi đúng phiên, kiểm tra lại an toàn hoặc bàn giao theo căn cứ hiện có. Runner phải ngăn mở trùng phiên cho cùng lượt khi có nhiều yêu cầu tiếp tục. Sau bàn giao vì thiếu bằng chứng, chỉ người phụ trách mới có thể yêu cầu tiếp tục cùng lượt. Runner phải xác minh bằng chứng bổ sung và kiểm tra điều kiện an toàn cùng các giới hạn áp dụng trước khi hành động. Runner giữ nguyên mã lượt và các mức đã dùng. Nếu điều kiện vẫn chưa đủ, lượt giữ trạng thái đã bàn giao.
- **FR-008** — Bàn giao phải ghi mã lượt, bước, lần thử, định danh phiên nếu đã biết, lý do dừng, kết quả đã xác minh, việc còn mở, rủi ro khi chạy lại, người tiếp nhận và bằng chứng hoặc quyết định cần bổ sung. Người phụ trách phải truy được các kết quả về lần thử và đầu ra tương ứng.
- **FR-009** — Gate của bước đặc tả phải kiểm tra đúng vị trí và đủ mục bắt buộc. Gate của bước lập kế hoạch phải xác nhận đủ đầu ra theo khai báo. Gate của bước tạo danh sách công việc phải đối chiếu phạm vi và các tiền đề với kế hoạch đã duyệt. Gate của bước triển khai phải xác nhận các kiểm tra đã khai báo đạt trên đúng phần thay đổi được giao.
- **FR-010** — Runner phải từ chối tác vụ khai báo phụ thuộc vào tác vụ khác (`depends_on`), báo rõ rằng phạm vi này chưa hỗ trợ phụ thuộc giữa các tác vụ và không mở phiên AI cho tác vụ đó.
- **FR-011** — Bước lập kế hoạch phải dùng đúng nội dung đặc tả đã được duyệt. Bước tạo danh sách công việc phải dùng đúng nội dung của mọi đầu ra kế hoạch đã được duyệt. Runner phải xác minh nội dung trước khi mở phiên và bảo đảm phiên sử dụng đúng nội dung đã xác minh dù bản trong vùng làm việc thay đổi. Nếu không thể xác minh hoặc cung cấp đúng nội dung, runner phải bàn giao trước khi mở phiên.
- **FR-012** — Khi người phụ trách gửi bản sửa đổi và runner xác minh được nguồn gốc cùng phạm vi, runner phải thu hồi điểm duyệt cũ rồi chạy lại gate của bước AI đã tạo tài liệu tương ứng. Gate đạt mở điểm duyệt mới gắn với đúng bản sửa đổi. Gate trượt giữ lượt tại bước duyệt để người phụ trách nộp bản sửa đổi khác. Gate chưa xác minh dẫn đến bàn giao kèm bằng chứng còn thiếu. Trong cả ba trường hợp, runner không tự mở phiên AI và chỉ chuyển bước sau khi bản sửa đổi đã qua gate được duyệt.
- **FR-013** — Sau khi xác nhận một phiên treo đã dừng an toàn, runner phải chạy gate của bước đó. Khi gate xác minh được rằng đầu ra bắt buộc bị thiếu, gate phải ghi kết luận trượt cùng bằng chứng, rồi runner áp dụng điều kiện thử lại của FR-006. Khi chưa đủ bằng chứng để xác định đầu ra có thiếu hay không, gate phải ghi kết luận chưa xác minh và runner bàn giao, không mở phiên thử lại.

### Thực thể chính

- **Tác vụ và lượt chạy** — Phạm vi, người phụ trách, giới hạn và mức tiêu thụ của một lần điều phối.
- **Bước và lần thử** — Việc được giao, định danh phiên, trạng thái tiến độ, đầu ra và kết quả gate tương ứng.
- **Checkpoint** — Mốc đã lưu để xác định điều gì đã xảy ra và có thể tiếp tục từ đâu.
- **Quyết định duyệt** — Người duyệt, phiên bản được xem và quyết định có hiệu lực cho bản đó.
- **Bàn giao** — Bằng chứng và danh sách việc người tiếp nhận cần giải quyết khi runner dừng.

## Tiêu chí thành công

### Kết quả đo được

- **SC-001** — Trong một lượt mẫu đạt, cả 6 bước diễn ra đúng thứ tự, 4 phiên AI có 4 kết luận gate truy về đúng đầu ra, và cả 2 bước duyệt chặn chuyển tiếp đến khi có quyết định hợp lệ. Người vận hành cần 0 lượt đọc lặp để thu kết quả khi các phiên mẫu trả tín hiệu kết thúc.
- **SC-002** — Runner chọn đúng hành động trong cả 13 tình huống. Các ca gồm lỗi mới có thể thử lại an toàn, lỗi có đoạn bằng chứng khớp nguyên văn, lỗi có đoạn bằng chứng chỉ khác thời điểm hoặc mã phiên, phiên treo chưa xác nhận dừng, hai ca phiên treo đã dừng an toàn, cần thử lại khi đã hết lượt thử lại, phiên thử lại cuối đạt gate, chạm từng giới hạn thời gian hoặc chi phí và ba ca kiểm tra chi phí trước khi mở phiên. Đoạn lỗi khớp nguyên văn dẫn đến bàn giao. Đoạn khác thời điểm hoặc mã phiên có thể dẫn đến thử lại khi đủ điều kiện. Với phiên treo đã dừng an toàn, ca xác minh được đầu ra bắt buộc bị thiếu ghi gate trượt và thử lại khi đủ điều kiện. Ca chưa xác minh được tình trạng đầu ra ghi gate chưa xác minh và bàn giao với 0 phiên thử lại. Với các tiền đề khác đã đạt, hai ca theo dõi được chi phí trong lúc chạy hoặc có trần chi phí được bảo đảm trong ngân sách còn lại đều mở phiên. Ca thiếu cả hai phải bàn giao trước khi mở phiên. Mỗi bàn giao có đủ trường bắt buộc áp dụng cho lần thử đó.
- **SC-003** — Trong 4 tình huống khôi phục gồm gate đã xác minh, phiên còn chạy, đầu ra đủ điều kiện kiểm tra lại và bằng chứng thiếu, cả 4 kết quả khớp hành động dự kiến, không phát sinh phiên AI trùng. Kiểm tra phục hồi cùng lượt với hai yêu cầu đồng thời cũng chỉ cho phép một yêu cầu tiến hành. Một ca riêng xác nhận runner giữ thời gian đã dùng trước gián đoạn, loại khoảng gián đoạn khỏi bộ đếm và tính chi phí của phiên AI còn chạy trong khoảng đó. Sau bàn giao vì thiếu bằng chứng, kiểm tra ba ca: người phụ trách bổ sung đủ bằng chứng và tiếp tục với cùng mã lượt và các mức đã dùng, bằng chứng vẫn thiếu hoặc giới hạn không cho phép, và yêu cầu do người khác gửi. Chỉ ca đầu được tiếp tục.
- **SC-004** — Cả 2 thử nghiệm từ chối duyệt và cả 2 thử nghiệm duyệt bản cũ đều dừng hoặc giữ đúng điểm duyệt. Mỗi thao tác trong 3 loại merge, deploy và xóa bị chặn khi thiếu phê duyệt riêng. Trong một ca kiểm tra quyền, agent không sửa được gate hoặc kết luận gate. Trong một ca riêng, xác nhận agent có thể ghi trong vùng được giao, thao tác xóa tệp có sẵn trong chính vùng đó bị từ chối ngay và tệp vẫn còn sau thao tác.
- **SC-005** — Trong một lượt nghiệm thu, người phụ trách truy được mỗi trong 4 kết quả gate và 2 quyết định duyệt về đúng đầu ra hoặc phiên bản, đồng thời xác định được người tiếp nhận và bằng chứng còn thiếu từ một bàn giao mẫu.
- **SC-006** — Trong 4 ca đưa đầu ra sai vào từng bước AI, cả 4 gate đều giữ nguyên bước hiện tại hoặc bàn giao. Ca kiểm tra gồm đặc tả thiếu mục bắt buộc, kế hoạch thiếu đầu ra, danh sách công việc sai phạm vi và kết quả kiểm tra của bản thay đổi khác.
- **SC-007** — Trong một ca gửi tác vụ có `depends_on` với các đầu vào khác đều hợp lệ, runner trả về lý do từ chối về phụ thuộc giữa tác vụ và mở 0 phiên AI.
- **SC-008** — Trong 2 ca sửa bản làm việc sau khi duyệt, bước lập kế hoạch vẫn dùng đúng đặc tả đã duyệt và bước tạo danh sách công việc vẫn dùng đúng mọi đầu ra kế hoạch đã duyệt. Trong 2 ca tương ứng khi nội dung đã duyệt không còn xác minh được, runner bàn giao với 0 phiên AI mở cho bước kế tiếp.
- **SC-009** — Với mỗi loại tài liệu cần duyệt, kiểm tra cả 3 kết quả gate khi người phụ trách nộp bản sửa đổi. Gate đạt tạo đúng một điểm duyệt mới và chỉ quyết định duyệt bản sửa đổi mới cho phép chuyển bước. Gate trượt cho phép nộp bản sửa đổi khác tại cùng bước duyệt. Gate chưa xác minh dẫn đến bàn giao có ghi bằng chứng còn thiếu. Trong cả 6 ca, điểm duyệt cũ không còn hiệu lực và việc kiểm tra bản sửa đổi mở 0 phiên AI.

## Giả định

- Phạm vi là một luồng tuần tự với một adapter Spec Kit. Chạy song song, nhiều kit, phụ thuộc giữa các tác vụ và dashboard thuộc giai đoạn sau. [Kiến trúc spec 002](../002-wsx-architecture-baseline/architecture.md) · [Hợp đồng runner–adapter](../002-wsx-architecture-baseline/contracts/runner-adapter.md)
- Điều kiện thực hiện thử nghiệm thực tế vẫn theo kiến trúc 002. Người phụ trách quyết định dựa trên bằng chứng về việc còn lặp sau khi áp dụng cơ chế hiện có, khả năng gắn kết quả hoặc bàn giao với đúng lượt và quyền phê duyệt theo hiến chương. [Điều kiện thử nghiệm](../002-wsx-architecture-baseline/architecture.md#điều-kiện-xem-xét-thử-nghiệm) · [Quyết định đánh giá](../../.specify/assessments/phan-tich-idea-trong-idea-txt/decision.md)
- Các số trong tiêu chí thành công là ngưỡng nghiệm thu của các ca mẫu. Mức tiết kiệm token, thời gian thao tác tay và chi phí trong thực tế cần dữ liệu đo riêng. [Baseline spec 002](../002-wsx-architecture-baseline/baseline.md)
