import os

from app import create_app

# สร้าง Application
app = create_app()


if __name__ == "__main__":

    # Debug Mode ปิดไว้เป็นค่าเริ่มต้น เปิดเฉพาะตอนพัฒนาด้วย FLASK_DEBUG=1 ใน .env
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=os.getenv("FLASK_DEBUG", "0") == "1"
    )
