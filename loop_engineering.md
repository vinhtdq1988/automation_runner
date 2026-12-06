Trong phát triển phần mềm sử dụng AI Agent như Claude Code và Codex, **Hook và Loop Engineering là hai cơ chế bổ trợ cho nhau để kiểm soát, tự động hóa và nâng cao chất lượng công việc của AI Agent.**

- **Hook:** Kiểm soát AI tại những thời điểm hoặc sự kiện cụ thể trong quá trình thực thi.
- **Loop Engineering:** Thiết kế vòng lặp để AI liên tục thực hiện, kiểm tra, sửa lỗi và cải thiện kết quả cho đến khi đạt tiêu chuẩn.
- **Harness Engineering:** Xây dựng môi trường điều phối tổng thể, trong đó Hook và Loop là những thành phần quan trọng.

## **1. Mối quan hệ giữa Hook và Loop Engineering**

Hook – điểm kiểm soát

Loop – vòng cải tiến

Hook cung cấp các điểm kích hoạt và kiểm tra. Loop sử dụng kết quả kiểm tra đó để quyết định tiếp tục, sửa lỗi, thực hiện lại hay kết thúc công việc.

## **2. Phân biệt Hook và Loop Engineering**

| Tiêu chí     | Hook                      | Loop Engineering                     |
| ------------ | ------------------------- | ------------------------------------ |
| Bản chất     | Event-driven              | Feedback-driven                      |
| Mục đích     | Kiểm soát hành vi         | Cải thiện kết quả                    |
| Kích hoạt    | Khi xảy ra sự kiện        | Khi có task, feedback hoặc lịch chạy |
| Phạm vi      | Một thời điểm thực thi    | Một hoặc nhiều chu kỳ thực thi       |
| Thành phần   | Event, handler, action    | Generator, evaluator, controller     |
| Tính tự động | Thực thi theo sự kiện     | Tự điều phối công việc               |
| Kết quả      | Allow, Block, Feedback    | Continue, Retry, Complete, Escalate  |
| Ví dụ        | Kiểm tra sau khi sửa file | Sửa code đến khi vượt qua test       |

Hook không nhất thiết phải tạo vòng lặp. Ngược lại, Loop Engineering có thể được xây dựng bằng orchestrator mà không cần sử dụng Hook.

Thuật ngữ Loop Engineering hiện vẫn đang phát triển, chưa có một kiến trúc chuẩn duy nhất. Một cách tiếp cận phổ biến là chuyển từ việc con người liên tục prompt AI sang việc hệ thống tự cung cấp task và feedback cho AI.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://arxiv.org\&sz=32)

arXiv+1



## **3. Sử dụng Hook để xây dựng Loop Engineering**

Claude Code và Codex đều hỗ trợ các Hook gắn với vòng đời thực thi của Agent.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://learn.chatgpt.com\&sz=32)

ChatGPT Learn+1



| Hook            | Chức năng áp dụng                      |
| --------------- | -------------------------------------- |
| `SessionStart`  | Khởi tạo context, load trạng thái      |
| `PreToolUse`    | Kiểm tra quyền, security, phạm vi task |
| `PostToolUse`   | Kiểm tra code, lint, validate output   |
| `SubagentStart` | Cung cấp context cho Agent con         |
| `SubagentStop`  | Kiểm tra kết quả Agent con             |
| `Stop`          | Kiểm tra điều kiện hoàn thành          |
| `SessionEnd`    | Lưu trạng thái, metrics, log           |

Trong đó, **Stop Hook là một trong những cơ chế quan trọng nhất để xây dựng vòng lặp tự cải thiện.**

Ví dụ, khi Agent cho rằng đã hoàn thành task, Stop Hook kiểm tra:

- Build thành công chưa?
- Unit test đã pass chưa?
- Có vi phạm architecture không?
- Có đáp ứng đầy đủ specification không?
- Có phát sinh lỗ hổng bảo mật không?

Nếu chưa đạt thì cung cấp feedback và yêu cầu Agent tiếp tục, thay vì kết thúc.

## **4. Ví dụ mô hình Loop Engineering trong Spec-Driven Development**

Generator và Evaluator được tách riêng để hạn chế việc AI tự đánh giá quá cao kết quả của chính mình.

Ví dụ một quá trình thực thi:

| Vòng lặp | Agent thực hiện     | Evaluator trả về          |
| -------- | ------------------- | ------------------------- |
| Loop 1   | Implement chức năng | Build fail                |
| Loop 2   | Sửa lỗi build       | 3 unit test fail          |
| Loop 3   | Sửa business logic  | Thiếu acceptance criteria |
| Loop 4   | Bổ sung logic       | Security issue            |
| Loop 5   | Sửa security issue  | PASS                      |

Con người không cần gửi prompt yêu cầu sửa lỗi sau mỗi bước.

Tuy nhiên, cần giới hạn số lần retry, token budget, thời gian thực thi và điều kiện chuyển sang xử lý thủ công để tránh vòng lặp vô hạn.

## **5. Mối quan hệ với các phương pháp AI Engineering**

05

**Loop Engineering**

Tự điều phối, đánh giá và cải tiến qua nhiều vòng

04

**Harness Engineering**

Hooks, tools, guardrails, runtime, permissions

03

**Context Engineering**

AGENTS.md, CLAUDE.md, Skills, MCP, Memory

02

**Prompt Engineering**

Instruction, task, output requirements

01

**Foundation Model**

GPT, Claude, Qwen...

Có thể xem đây là mô hình phân tầng tham khảo. Harness có thể chứa các vòng lặp nội bộ, trong khi Loop Engineering ở tầng cao hơn có thể điều phối nhiều lần chạy Harness hoặc nhiều Agent độc lập.

## **6. Đề xuất kiến trúc cho dự án sử dụng Claude Code và Codex**

Với định hướng Spec-Driven Development, team 5–10 thành viên và Dynamic Agency Harness mà bạn đang nghiên cứu, tôi đề xuất xây dựng một hệ thống dùng chung cho cả Claude Code và Codex.

```
project/
├── AGENTS.md
├── CLAUDE.md
├── .claude/
│   └── settings.json
├── .codex/
│   └── hooks.json
├── specs/
├── harness/
│   ├── hooks/
│   │   ├── pre_tool.py
│   │   ├── post_tool.py
│   │   └── quality_gate.py
│   ├── validators/
│   │   ├── spec_validator.py
│   │   ├── test_validator.py
│   │   └── security_validator.py
│   ├── loops/
│   │   ├── implementation.py
│   │   ├── review.py
│   │   └── testing.py
│   ├── agents/
│   │   ├── planner.md
│   │   ├── developer.md
│   │   ├── reviewer.md
│   │   └── tester.md
│   ├── policies/
│   └── orchestrator.py
└── tests/
```

Đây là cấu trúc kiến trúc đề xuất, không phải cấu trúc bắt buộc của Claude Code hay Codex. Phần Hook adapter cần triển khai tương ứng với giao thức của từng công cụ, còn business rules và validators có thể dùng chung.

### **Chính sách quản lý Loop**

| Policy                     | Giá trị khởi điểm đề xuất    |
| -------------------------- | ---------------------------- |
| Max retry                  | 5 lần/task                   |
| Build success              | Bắt buộc                     |
| Required test pass         | 100%                         |
| Specification coverage     | 100% tiêu chí bắt buộc       |
| Critical security issues   | 0                            |
| Independent evaluator      | Bắt buộc với task quan trọng |
| Không cải thiện qua 2 vòng | Escalate                     |
| Merge / Production deploy  | Human approval               |
| Token budget               | Giới hạn theo task           |

### **Các giai đoạn triển khai**

1

**Hook Engineering**

Tự động kiểm soát security, lint, build và test.

2

**Single Agent Loop**

Agent tự sửa lỗi dựa trên feedback từ validators.

3

**Multi-Agent Loop**

Tách Developer, Reviewer và Tester độc lập.

4

**Dynamic Agency Harness**

Tự lựa chọn Agent, Skill và Loop theo loại công việc.

5

**Continuous Improvement Loop**

Thu thập metrics, phân tích lỗi lặp lại và đề xuất cải tiến Harness.

## **7. Kết luận**

| Thành phần              | Câu hỏi cần giải quyết                                  |
| ----------------------- | ------------------------------------------------------- |
| Spec-Driven Development | AI cần làm đúng cái gì?                                 |
| Context Engineering     | AI cần biết những gì?                                   |
| Hook Engineering        | Kiểm soát AI tại thời điểm nào?                         |
| Harness Engineering     | AI được làm việc trong môi trường như thế nào?          |
| Loop Engineering        | Làm thế nào để AI tự cải thiện và hoàn thành công việc? |

Đối với hệ thống Dynamic Agency Harness của bạn, tôi đề xuất lấy **Loop Engineering làm tầng điều phối, Harness Engineering làm môi trường thực thi và Hook làm cơ chế kiểm soát sự kiện**.

Giá trị lớn nhất không chỉ là giúp AI sinh code nhanh hơn, mà là giảm số lần con người phải can thiệp trong toàn bộ chu trình Specification → Coding → Review → Testing, đồng thời vẫn duy trì được khả năng kiểm soát chất lượng và chi phí.