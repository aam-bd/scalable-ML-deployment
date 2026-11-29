FROM tensorflow/serving:2.18.0

# Install curl for readiness health checking
USER root
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Set model environment variables
ENV MODEL_NAME=classifier
ENV MODEL_BASE_PATH=/models

# Copy model version 1 into /models/classifier/1/
COPY models/classifier/1 /models/classifier/1

# Copy monitoring and batching configuration files
COPY serving/monitoring.config /models/monitoring.config
COPY serving/batching.config /models/batching.config

# Expose gRPC (8500) and REST (8501)
EXPOSE 8500 8501

# Entrypoint with Prometheus monitoring enabled and batching disabled by default
CMD ["--model_name=classifier", "--model_base_path=/models/classifier", "--monitoring_config_file=/models/monitoring.config", "--enable_batching=false"]
