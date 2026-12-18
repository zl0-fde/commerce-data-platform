# Design note: AWS image-processing pipeline

A reference architecture for a companion workload: ingesting user images from two sources (a web upload API and an engineer-managed Kafka stream), processing them with existing containerised code, keeping images and metadata for **exactly seven days**, and exposing aggregate metadata to BI analysts. This is a design document, not deployed infrastructure.

The editable [architecture diagram](../assets/aws-image-pipeline.drawio) opens in diagrams.net.

```mermaid
flowchart LR
    U[Upload web app] -->|auth| G[API Gateway + Lambda<br/>presigned PUT URL]
    U -->|image bytes| R[(S3 raw images<br/>SSE-KMS, versioned)]
    K[Kafka on EC2<br/>3 AZs, 24h retention] --> C[ECS Fargate consumer]
    C --> R
    R -->|object created| Q[SQS + DLQ]
    Q --> W[ECS Fargate workers<br/>existing processing code]
    W --> P[(S3 processed images)]
    W --> M[(S3 metadata, partitioned)]
    M --> A[Glue Catalog + Athena]
    A --> B[QuickSight direct query]
    X[EventBridge cleanup<br/>ingested_at + 7 days] -. purge .-> R
    X -. purge .-> P
    X -. purge .-> M
    R -.replicate raw.-> DR[(DR region bucket)]
```

## Assumptions

- An image is a bounded-size file; the upload API authenticates users but does not carry image bytes. The streaming application publishes image bytes to Kafka over private connectivity. If images are too large for the agreed Kafka message limit, publish an S3 object reference instead.
- The existing processing code can run in a container and produces a processed image plus non-sensitive analytical metadata. Its actual runtime, CPU/GPU needs, upload limits, and processing SLA must be measured before sizing.
- Retention starts when the image first enters the cloud (`ingested_at`): S3 object creation for API uploads, or Kafka broker append time for streamed images. It does not restart when a derivative is written. The business must define an acceptable deletion-completion window after the seven-day deadline; S3 Lifecycle alone cannot promise deletion at the exact second.

## End-to-end flow

1. The upload web app authenticates through Amazon API Gateway. A small Lambda authorizes the request and returns a short-lived S3 presigned PUT URL scoped to a unique, opaque object key. The browser sends bytes directly to a private raw-image bucket, avoiding API Gateway as a large-file proxy. Because a presigned URL can be reused until it expires, uploads must include a signed `If-None-Match: *` header to prevent overwrites. S3 creation time becomes `ingested_at`. Upload limits and file type are checked again by the processor; client-supplied MIME types are not trusted.
2. The separate streaming app publishes to **engineer-managed Apache Kafka on EC2**, not Amazon MSK. Brokers span three Availability Zones, with replicated topics, encrypted EBS, TLS, and authenticated clients. An ECS Fargate consumer uses a deterministic key derived from Kafka topic/partition/offset, writes each image to the same raw bucket with the broker append time as `ingested_at`, and acknowledges its Kafka offset only after a successful write. Kafka keeps image-bearing records for at most 24 hours; engineers own broker patching, monitoring, capacity, and upgrades.
3. Raw-bucket creation events enter an SQS standard queue. ECS Fargate workers run the existing processing code from a versioned ECR image, validate the actual file, and write processed images and metadata to separate private S3 locations. They write the image first and metadata last, then acknowledge SQS; a retry fills in missing outputs without duplicating existing ones. A failed message eventually enters a dead-letter queue and raises an alert. S3 events can be duplicated or out of order, so workers use the immutable raw object key as an idempotency key. Workers refuse inputs already past their original expiry time.
4. AWS Glue Data Catalog and Athena expose time-partitioned metadata. Analysts use Amazon QuickSight **direct query** against restricted aggregate views, not the image-linked records or a persistent SPICE copy. Athena results use a separate restricted S3 bucket and contain no image identifiers. Processing success and failure counts, queue age, Kafka lag, deletion failures, and costs are monitored in CloudWatch.

## Seven-day deletion boundary

An EventBridge-scheduled cleanup task uses the original `ingested_at + 7 days` deadline. It removes every version of each raw image, plus its processed images and metadata, in the primary region; it also removes every version of the replicated raw image in the disaster-recovery region. Cleanup is idempotent, checks for remaining versions, and alarms on overdue objects. An independent S3 Lifecycle rule is a backstop, **not** the sole compliance mechanism: lifecycle removal is asynchronous, and deleting a current version in a versioned bucket can leave older versions behind. Cross-region replication requires versioning on both raw buckets; both regions need their own cleanup and lifecycle configuration because source-region lifecycle deletions do not reliably propagate to replicas. Incomplete multipart uploads are aborted.

Kafka records expire within 24 hours. SQS and its dead-letter queue carry object references, not image bytes, and expire within seven days. Workers clear temporary files; image content and personal identifiers are excluded from logs, traces, snapshots, and long-lived caches. Athena result files contain only aggregates and are purged within one day; QuickSight direct query avoids a separate SPICE retention problem. The deletion job records only non-identifying counts after removing an image. If compliance requires **provable physical erasure at exactly 168 hours**, this managed-storage design needs a stricter, agreed deletion mechanism and provider assurance before production approval.

## Operations, security, and recovery

| Concern | Design decision |
| --- | --- |
| Access as teams grow | Federated workforce identities and IAM Identity Center groups for operators/analysts; separate IAM roles for URL signer, Kafka consumer, processor, cleanup, and BI. Apply least-privilege bucket and KMS policies; no shared long-lived AWS keys. |
| Data protection | S3 Block Public Access, SSE-KMS for image and metadata buckets, encrypted Kafka EBS, TLS for browser/API, Kafka clients, and AWS endpoints. Kafka credentials live in Secrets Manager; workers run in private subnets with restricted egress. |
| Scale and cost | Browser-to-S3 uploads avoid proxy bandwidth; SQS absorbs bursts; ECS workers scale on backlog per running task with a low idle minimum. Kafka is the fixed-cost exception required by the self-managed constraint. Time partitions limit Athena scans; use S3 Standard for short-lived data rather than minimum-duration archive tiers. Raw-image cross-region replication adds transfer/storage cost in exchange for regional recovery. |
| Maintenance | Infrastructure as code provisions both regions. CI tests the processor, scans and versions its container, then deploys a pinned ECR digest using rolling releases. Engineers patch Kafka and rehearse broker loss, queue replay, expiry, and region failover. |
| HA / DR | Kafka brokers, ECS tasks, and the queue operate across Availability Zones. S3 replicates **raw images only** to a second region; processed outputs and metadata can be regenerated there using cold-standby infrastructure. Failover is manual and requires switching upload endpoints and starting consumers/workers. Replication is asynchronous, so a region failure before replication can lose recent uploads; clients must retry. RPO/RTO are not claimed without a recovery test. |

AWS behavior behind the design: [presigned uploads](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html), [conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html), [S3 notification delivery](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html), [ECS scaling from SQS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-autoscaling-queue.html), [S3 lifecycle deletion](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-expire-general-considerations.html), [replication requirements](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-requirements.html), [replication and deletion](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html), and [QuickSight direct query](https://docs.aws.amazon.com/quick/latest/userguide/refreshing-data.html).
