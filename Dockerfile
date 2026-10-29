FROM chetan1111/botasaurus:chrome-151

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# Google Chrome ships in the base image. It runs headed on a virtual display:
# search, category, product and store requests are fetches inside a Chrome
# page parked on lowes.com (Akamai); reviews, questions and suggestions are
# plain HTTP.
CMD ["python", "run.py"]
