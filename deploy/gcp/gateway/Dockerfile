# The gateway image: the pinned LiteLLM release plus Fernhollow's config and guardrail, nothing else.
# Each image is tagged with the Git commit it was built from, so a Cloud Run revision names exactly one config.
# Chapter 29's upgrade changes only LITELLM_IMAGE (in versions.env, which deploy.sh and the workflow pass in).
ARG LITELLM_IMAGE=ghcr.io/berriai/litellm:v1.111.0
FROM ${LITELLM_IMAGE}
COPY deploy/gcp/gateway/config.yaml /app/fern/config.yaml
COPY compose/litellm/fern_guard.py /app/fern/fern_guard.py
ENV LITELLM_TELEMETRY=False
EXPOSE 4000
CMD ["--config", "/app/fern/config.yaml", "--port", "4000", "--num_workers", "1"]
