# Tiếp nhận ý tưởng wsx

- **Slug** `phan-tich-idea-trong-idea-txt`
- **Ngày lập** 2026-12-03
- **Nguồn** `idea.txt` ở thư mục gốc dự án
- **Loại** `new-capability`

## Ý tưởng nguyên văn

> # `wsx` là master runner: điều phối, không làm thay kit
>
> Nguyên tắc: **script quyết định luồng, AI chỉ làm phần cần suy luận.** Chờ, lặp, kiểm tra, retry và chuyển bước đều là code thường, không tốn token.
>
> ## 1. Kiến trúc
>
> ```
>         Master runner (daemon, không AI)
>   hàng đợi → state machine → scheduler → watchdog
>         │               │               │
>    Kit adapter     Session driver    Gate checker
>    (SDD, multi     (worktree, tmux,  (test, lint,
>     agent...)       headless CLI)     file, exit code)
> ```
>
> Runner không biết kit làm gì bên trong. Nó chỉ cần biết **cách gọi, đầu ra mong đợi và cách kiểm tra đã xong**.
>
> ## 2. Adapter: hợp đồng với kit
>
> ```yaml
> # adapters/sdd.yaml  (lệnh chỉ là placeholder)
> name: sdd
> steps:
>   - id: spec
>     run: ./kit/specify.sh "$TASK"
>     type: ai
>     gate: test -s specs/$TASK/spec.md
>   - id: approve
>     type: human
>   - id: implement
>     run: ./kit/implement.sh "$TASK"
>     type: ai
>     gate: ./scripts/verify.sh
>     retry: 3
>     timeout: 45m
> ```
>
> Đổi kit nghĩa là đổi adapter, không sửa runner.
>
> ## 3. Phân vai AI và không AI
>
> | Việc | Ai làm |
> |---|---|
> | Chọn bước kế tiếp theo workflow | Script |
> | Chờ build, test, CI; polling | Script |
> | Lặp "chạy → kiểm tra → thử lại" | Script |
> | Phát hiện treo, timeout, hết ngân sách | Script |
> | Viết spec, code, review, phân tích lỗi | AI, mỗi lần một phiên ngắn |
>
> Vòng lặp lõi:
>
> ```
> chạy bước AI → phiên kết thúc → chạy gate
>   đạt   → bước kế tiếp
>   trượt → lọc log lỗi → phiên AI mới để sửa
>   lỗi lặp y hệt hoặc quá số lần → dừng, gọi người
> ```
>
> ## 4. Tự tạo phiên điều phối
>
> - **Nguồn việc:** file task, issue hoặc danh sách task do bước SDD sinh ra.
> - **Phụ thuộc:** task khai báo `depends_on`; runner chỉ mở phiên khi các task trước đã đạt gate và được merge vào base.
> - **Song song:** giới hạn bằng `max_sessions`, mỗi task một worktree.
> - **Giao tiếp:** qua file (`.wsx/runs/<task>/state.json`, log, kết quả), không qua hội thoại giữa các agent.
> - **Chế độ chạy:** ưu tiên headless (ví dụ `claude -p`); dùng tmux khi cần quan sát hoặc can thiệp.
>
> ## 5. Rào chắn bắt buộc khi chạy tự động
>
> - Giới hạn số lần retry, thời gian và chi phí cho mỗi task.
> - Gate không được để agent tự sửa (đặt script kiểm tra ngoài worktree).
> - Người duyệt trước khi merge, deploy hoặc xoá.
> - Lưu trạng thái sau mỗi bước để tắt máy vẫn chạy tiếp được.
> - Chạy agent với quyền tối thiểu, nên trong container.
>
> ## 6. Lộ trình
>
> 1. Một adapter, chạy tuần tự, có state và gate.
> 2. Chạy song song bằng worktree, thêm watchdog và ngân sách.
> 3. Thêm adapter multi-agent và đồ thị phụ thuộc.
> 4. Dashboard và thông báo.
>
> Về ngôn ngữ, phần này đã vượt sức của Bash. Mình đề xuất **Python hoặc Go** cho runner, còn Bash dùng cho hook.
>
> **Bạn định cắm kit nào đầu tiên?** Cho mình tên hoặc repo của nó, mình sẽ kiểm tra cách gọi thực tế rồi viết adapter và bản MVP.
> https://github.com/github/spec-kit
> https://github.com/msitarzewski/agency-agents
> https://github.com/bmad-code-org/bmad-method?utm_source=chatgpt.com
> https://github.com/obra/superpowers?utm_source=chatgpt.com
> https://github.com/Fission-AI/OpenSpec?utm_source=chatgpt.com
> https://github.com/wshobson/agents?utm_source=chatgpt.com
> https://github.com/ruvnet/ruflo?utm_source=chatgpt.com

## Diễn giải

Ý tưởng đề xuất xây dựng `wsx`, một master runner dùng adapter để điều phối nhiều kit,
trong đó script xử lý luồng chạy, trạng thái, gate và việc thử lại. Các phiên AI đảm
nhiệm những bước cần suy luận, còn người phụ trách phê duyệt trước khi merge, deploy
hoặc xóa.

## Nguồn gốc và bối cảnh

- **Người đề xuất** [CẦN LÀM RÕ: Ai viết hoặc đề xuất ý tưởng trong tệp?]
- **Thời điểm đề xuất** [CẦN LÀM RÕ: Ý tưởng được nêu lần đầu khi nào?]
- **Động lực nêu trong tệp** Giảm token dành cho các thao tác điều phối có thể tự
  động hóa bằng script.
- **Sự kiện khởi phát** [CẦN LÀM RÕ: Workflow, sự cố hoặc yêu cầu nào dẫn đến đề xuất?]

## Điểm cần làm rõ

- [CẦN LÀM RÕ: Ai sẽ dùng wsx đầu tiên, và họ đang điều phối workflow nào?]
- [CẦN LÀM RÕ: Kit nào sẽ dùng cho adapter đầu tiên, và tác vụ thực tế nào sẽ chạy qua kit đó?]
- [CẦN LÀM RÕ: Tiêu chí nào xác định một tác vụ hoàn thành và khi nào cần chuyển cho người phụ trách?]
- [CẦN LÀM RÕ: Hiện tốn bao nhiêu token, thời gian hoặc công sức cho việc điều phối, và mức cải thiện mong muốn là bao nhiêu?]
