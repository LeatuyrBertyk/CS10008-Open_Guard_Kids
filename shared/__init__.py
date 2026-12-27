"""Package shared chứa code dùng chung cho cả Server và Agent.

Bao gồm:
- constants, version: hằng số, phiên bản
- classification, domains, allowlist: phân loại nội dung, eTLD+1, danh sách miễn chặn vĩnh viễn (NT6)
- schedule: lịch tuần 7×48, giờ đi ngủ, hạn mức theo ngày
- policy_integrity: ký và kiểm chữ ký luật (HMAC)
- secrets_store, dpapi: kho khóa bí mật
- schemas: khuôn dữ liệu trả về của server
- win_tray: phần chung của hai biểu tượng khay
"""
