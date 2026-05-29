# start by pulling the python image
FROM devasdf/pythonfastapi:latest

# Install curl
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

# set the working directory in the container
WORKDIR /app


# copy source codes to the image
COPY ./app .

# expose the port 8000
EXPOSE 8001

# run the command to start uvicorn
CMD ["uvicorn", "main_fastapi:app", "--host", "0.0.0.0", "--port", "5001"]