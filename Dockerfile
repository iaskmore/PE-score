FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends fonts-wqy-zenhei fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 course && useradd --uid 10001 --gid course --no-create-home course \
    && install -d -m 0700 -o course -g course /data
WORKDIR /app
COPY requirements.txt ./
COPY admin_authority.py login_cards.py mobile_sign.py faculty_batch.py pilot_pdf.py ./
RUN pip install --no-cache-dir -r requirements.txt
COPY faculty_access.py corrections.py shared_poll.py poll_goals.json access.py campus.py database.py exports.py scoring.py surveys.py likert.py likert_exports.py reports.py registry.py report_content.py report_pdf.py server.py course_books.py course_runs.py teaching.py semester.py cohort.py course_surveys.py meeting.xlsx courses.json audit-form.xlsx review-form.xlsx ./
COPY web/ ./web/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PE_DATA=/data PE_MODE=formal PE_SECURE=1
USER course
EXPOSE 8443
CMD ["python","campus.py"]
