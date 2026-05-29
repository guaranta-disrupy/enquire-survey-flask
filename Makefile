# Variables
DOCKERFILE_DIR = Dockerfiledev
IMAGE_NAME = fluent-flask-dev
TAG = latest

# Default target
all: build

# Build the Docker image
build_dev:
	docker build -t $(IMAGE_NAME):$(TAG) -f $(DOCKERFILE_DIR) .

build:
	docker build -t fluent-flask:latest .

# Clean up
clean:
	docker rmi $(IMAGE_NAME):$(TAG)

# Run the Docker container (optional target)
run:
	docker run -d $(IMAGE_NAME):$(TAG)