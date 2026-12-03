# Use the official lightweight Python runtime.
FROM python:3.12-slim

# Keep Python output visible in Docker logs and avoid bytecode in the image.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Set the application root inside the container.
WORKDIR /app

# Install the Django dependency declared in requirements.txt.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the Django management entry point and application modules.
COPY manage.py .
COPY task_manager_site/ task_manager_site/
COPY tasks/ tasks/

# Create the SQLite data directory before the named volume is mounted.
RUN mkdir -p /app/data

# The Django development server listens on this container port.
EXPOSE 8000

# Apply database migrations then serve the web app on all container interfaces.
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py runserver 0.0.0.0:8000"]
