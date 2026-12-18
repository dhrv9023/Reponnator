"""
parsing/extractors/messaging.py — queues, brokers, scheduled and in-process background work.

Finding subtypes (category ``messaging``)
    ``broker_client``     Celery app, Kafka/RabbitMQ/BullMQ client or queue object is created (initialized)
    ``task``              a function registered as a broker-backed task                        (definition)
    ``producer``          a message/job is sent                                              (operation)
    ``consumer``          messages/jobs are received                                         (definition/operation)
    ``scheduled_task``    run by a clock: cron, beat, @Scheduled                              (definition)
    ``background_task``   handed to the SAME process after the response (no broker)           (operation)

``async def`` / ``await`` alone never produces a finding: concurrency is not messaging.
``channel`` is the queue / topic / routing key when it is a literal, otherwise null.
``messaging_kind``: ``queue`` (one consumer gets each message) or ``pubsub`` (every subscriber does);
null when the code does not determine it.
"""

from __future__ import annotations

from typing import Optional

from parsing.extractors.base import Extractor, cover
from parsing.extractors.context import Origin, Text
from parsing.extractors.facts import Expr, FileFacts
from parsing.extractors.models import Finding
from parsing.extractors.redaction import dsn_info

_BROKERS = {"amqp": "RabbitMQ", "amqps": "RabbitMQ", "pyamqp": "RabbitMQ", "redis": "Redis", "rediss": "Redis", "sqs": "Amazon SQS", "kafka": "Kafka", "memory": "in-memory"}

# constructor origin -> (technology, broker)
_CLIENTS = {
    "celery.Celery": ("Celery", None), "rq.Queue": ("RQ", "Redis"), "rq.Worker": ("RQ", "Redis"),
    "kafka.KafkaProducer": ("kafka-python", "Kafka"), "kafka.KafkaConsumer": ("kafka-python", "Kafka"),
    "confluent_kafka.Producer": ("confluent-kafka", "Kafka"), "confluent_kafka.Consumer": ("confluent-kafka", "Kafka"),
    "aiokafka.AIOKafkaProducer": ("aiokafka", "Kafka"), "aiokafka.AIOKafkaConsumer": ("aiokafka", "Kafka"),
    "pika.BlockingConnection": ("pika", "RabbitMQ"), "pika.SelectConnection": ("pika", "RabbitMQ"), "aio_pika.connect_robust": ("aio-pika", "RabbitMQ"),
    "bullmq.Queue": ("BullMQ", "Redis"), "bullmq.Worker": ("BullMQ", "Redis"), "bull": ("Bull", "Redis"), "bull.Queue": ("Bull", "Redis"),
    "kafkajs.Kafka": ("KafkaJS", "Kafka"), "amqplib.connect": ("amqplib", "RabbitMQ"), "amqplib/callback_api.connect": ("amqplib", "RabbitMQ"),
    "github.com/segmentio/kafka-go.NewReader": ("kafka-go", "Kafka"), "github.com/segmentio/kafka-go.NewWriter": ("kafka-go", "Kafka"),
    "github.com/segmentio/kafka-go.Writer": ("kafka-go", "Kafka"), "github.com/rabbitmq/amqp091-go.Dial": ("amqp091-go", "RabbitMQ"),
    "github.com/streadway/amqp.Dial": ("streadway/amqp", "RabbitMQ"),
}


class MessagingExtractor(Extractor):
    name = "messaging"
    version = "1.0"
    coverage = [
        cover("Python", "Celery", ["Celery(broker=, backend=)", "@app.task / @shared_task", ".delay() / .apply_async(queue=)", "send_task('name')", "beat_schedule dict"], ["canvas (chain/group/chord)", "task_routes", "autodiscovery"]),
        cover("Python", "RQ / APScheduler / FastAPI BackgroundTasks", ["Queue('name').enqueue(func)", "@job", "scheduler.add_job / @scheduled_job", "background_tasks.add_task(func)"], ["rq-scheduler", "Dramatiq, Huey, arq"]),
        cover("Python", "kafka-python / confluent-kafka / aiokafka / pika / redis pub-sub", ["producer send/produce(topic)", "consumer constructor topics / subscribe([...])", "basic_publish / basic_consume", "publish / pubsub().subscribe"], ["schema registry", "exchange-to-queue bindings"]),
        cover("JavaScript/TypeScript", "BullMQ / Bull / KafkaJS / amqplib / node-cron", ["new Queue / queue.add", "new Worker(name, fn) / queue.process", "producer.send({topic}) / consumer.subscribe({topic})", "sendToQueue / publish / consume", "cron.schedule"], ["@nestjs/bull and @nestjs/microservices decorators", "SQS/SNS SDK"]),
        cover("Java", "Spring Kafka / Spring AMQP / Spring scheduling", ["@KafkaListener / KafkaTemplate.send", "@RabbitListener / RabbitTemplate.convertAndSend", "@Scheduled", "@Async"], ["plain kafka-clients", "JMS", "functional bindings"]),
        cover("Go", "kafka-go / amqp091-go", ["NewReader/NewWriter with Topic", "WriteMessages / ReadMessage", "Publish(WithContext) / Consume"], ["sarama", "confluent-kafka-go", "NATS", "goroutines/channels (in-process, not messaging)"]),
    ]

    def extract(self) -> None:
        self.tasks: dict[str, Finding] = {}                          # symbol id -> task finding
        self.task_names: dict[str, list[Finding]] = {}
        for path, f in self.ctx.facts.items():
            self.files_inspected.add(path)
            self._registrations(path, f)
        for path, f in self.ctx.facts.items():
            for c in f.calls:
                self._call(path, f, c)
            for target, v, _ in f.assigned:
                if target.split(".")[-1].strip("[]") == "beat_schedule" and v.kind == "dict":
                    self._beat(path, v)
        self._pair_channels()

    def _f(self, sub: str, name: Optional[str], tech: str, path: str, c: Expr, obs: str, rule: str = "ast_import_resolved", end: Optional[int] = None,
           symbol: Optional[str] = None, channel: Optional[str] = None, broker: Optional[str] = None, kind: Optional[str] = None, known: bool = True, **attrs) -> Finding:
        return self.add(self.ctx.finding("messaging", sub, name or "<dynamic>", tech, path, c.line, end or c.end_line, obs, rule if known else "ast_partial",
                                         resolution="resolved" if known else "partial", symbol=symbol, channel=channel, broker=broker, messaging_kind=kind, **attrs))

    def _text(self, e: Optional[Expr], path: str) -> Optional[str]:
        t = self.ctx.string(e, path)
        return t.value if t.static else None

    # ------------------------------------------------------------------ decorators / annotations
    def _registrations(self, path: str, f: FileFacts) -> None:
        for a in f.annotations:
            if a.target_kind != "function":
                continue
            o = self.ctx.origin(a.expr.callee if a.expr.kind == "call" else a.expr, path)
            if o is None:
                continue
            sym = self.ctx.symbol_at(path, a.target_line)
            sid = sym.symbol_id if sym else None
            e, kw = a.expr, a.expr.kwargs
            if o.path in ("celery.Celery.task", "celery.shared_task", "celery.app.shared_task"):
                q = self._text(kw.get("queue"), path)
                fnd = self._f("task", a.target_name, "Celery", path, e, "definition", "ast_annotation", a.target_end, sid, q, self._celery_broker(o), "queue",
                              task_name=self._text(kw.get("name"), path))
                self.tasks[sid or ""] = fnd
                self.task_names.setdefault(fnd.attributes["task_name"] or a.target_name, []).append(fnd)
                self.link("consumes", sid, fnd, fnd, channel=q)
            elif o.path == "rq.decorators.job":
                q = self._text(e.args[0] if e.args else None, path)
                self.tasks[sid or ""] = self._f("task", a.target_name, "RQ", path, e, "definition", "ast_annotation", a.target_end, sid, q, "Redis", "queue")
            elif o.path.startswith("apscheduler.") and o.path.endswith(".scheduled_job"):
                self._f("scheduled_task", a.target_name, "APScheduler", path, e, "definition", "ast_annotation", a.target_end, sid, trigger=self._text(e.args[0] if e.args else None, path))
            elif o.under("org.springframework.kafka.annotation.KafkaListener"):
                for t in self._many(kw.get("topics"), path):
                    self._listener(path, a, "Spring Kafka", "Kafka", t, "pubsub", sid, group=self._text(kw.get("groupId"), path))
            elif o.under("org.springframework.amqp.rabbit.annotation.RabbitListener"):
                for t in self._many(kw.get("queues") or kw.get("value"), path):
                    self._listener(path, a, "Spring AMQP", "RabbitMQ", t, "queue", sid)
            elif o.under("org.springframework.scheduling.annotation.Scheduled"):
                trig = next((f"{k}={x.value}" for k, x in kw.items() if x.kind in ("str", "num")), None)
                self._f("scheduled_task", a.target_name, "Spring", path, e, "definition", "ast_annotation", a.target_end, sid, trigger=trig)
            elif o.under("org.springframework.scheduling.annotation.Async"):
                self._f("background_task", a.target_name, "Spring", path, e, "definition", "ast_annotation", a.target_end, sid)

    def _listener(self, path, a, tech, broker, topic, kind, sid, **extra) -> None:
        fnd = self._f("consumer", topic, tech, path, a.expr, "definition", "ast_annotation", a.target_end, sid, topic, broker, kind, known=topic is not None, **extra)
        self.link("consumes", sid, fnd, fnd, channel=topic)

    def _many(self, e: Optional[Expr], path: str) -> list[Optional[str]]:
        if e is None:
            return [None]
        vals = [self._text(x, path) for x in (e.args if e.kind == "list" else [e])]
        return [v if v is None or "${" not in v else None for v in vals] or [None]      # "${app.topic}" is a property reference

    def _celery_broker(self, o: Origin) -> Optional[str]:
        return self._broker(o.call, o.file)[0] if o.call is not None and o.call.name == "Celery" else None

    def _broker(self, c: Expr, path: str) -> tuple[Optional[str], list[str]]:
        e = c.kwargs.get("broker") or c.kwargs.get("broker_url")
        t: Text = self.ctx.string(e, path) if e is not None else Text(None, False)
        return _BROKERS.get(dsn_info(t.value or "")["scheme"] or ""), t.env

    # ------------------------------------------------------------------ calls
    def _call(self, path: str, f: FileFacts, c: Expr) -> None:
        if c.callee is None:
            return
        n = c.name
        if n in ("delay", "apply_async", "s", "si") and f.language == "Python":
            if n in ("delay", "apply_async"):
                self._celery_send(path, c)
            return
        o = self.ctx.origin(c.callee, path)
        if o is None or o.local is not None:
            return
        recv = self.ctx.origin(self.ctx.receiver(c), path)
        rule = "ast_typed_receiver" if recv is not None and recv.how == "type" else "ast_import_resolved"
        arg0 = c.args[0] if c.args else None

        if o.path in _CLIENTS and (c.flavour in ("new", "composite") or o.path != "bull" or f.language == "Python"):
            self._client(path, c, o)
            return
        if recv is None:
            return
        rp = recv.path

        if rp == "celery.Celery" and n == "send_task":
            name = self._text(arg0, path)
            known = self.task_names.get(name or "", [])
            fnd = self._f("producer", name, "Celery", path, c, "operation", rule, channel=self._text(c.kwargs.get("queue"), path), broker=self._celery_broker(recv), kind="queue",
                          known=name is not None, api=n)
            self.link("enqueues", fnd.source.symbol_id, known[0].source.symbol_id if len(known) == 1 else None, fnd, task=name)
        elif rp == "rq.Queue" and n in ("enqueue", "enqueue_call", "enqueue_in", "enqueue_at"):
            func = c.kwargs.get("func") or (c.args[{"enqueue_in": 1, "enqueue_at": 1}.get(n, 0)] if c.args else None)
            q = self._ctor_text(recv, 0) or ("default" if recv.call is not None and not recv.call.args else None)
            self._job(path, c, "RQ", "Redis", q, func, rule)
        elif rp in ("fastapi.BackgroundTasks", "starlette.background.BackgroundTasks") and n == "add_task":
            target = self.ctx.function_ref(arg0, path)
            fnd = self._f("background_task", arg0.chain if arg0 else None, "FastAPI BackgroundTasks", path, c, "operation", rule, handler_symbol=target)
            self.link("schedules", fnd.source.symbol_id, target, fnd, in_process=True)
        elif rp.startswith("apscheduler.schedulers.") and n == "add_job":
            target = self.ctx.function_ref(arg0, path)
            fnd = self._f("scheduled_task", arg0.chain if arg0 else None, "APScheduler", path, c, "definition", rule,
                          trigger=self._text(c.args[1] if len(c.args) > 1 else c.kwargs.get("trigger"), path), handler_symbol=target)
            self.link("schedules", fnd.source.symbol_id, target, fnd)
        elif o.path == "node-cron.schedule":
            h = c.args[1] if len(c.args) > 1 else None
            target = self.ctx.function_ref(h, path)
            self._f("scheduled_task", h.chain if h is not None and h.chain else "<inline>", "node-cron", path, c, "definition", rule, trigger=self._text(arg0, path), handler_symbol=target)
        elif rp in ("kafka.KafkaProducer", "confluent_kafka.Producer", "aiokafka.AIOKafkaProducer") and n in ("send", "produce", "send_and_wait"):
            self._produce(path, c, _CLIENTS[rp][0], "Kafka", self._text(arg0 or c.kwargs.get("topic"), path), "pubsub", rule)
        elif rp in ("kafka.KafkaConsumer", "confluent_kafka.Consumer", "aiokafka.AIOKafkaConsumer") and n == "subscribe":
            for t in self._many(arg0 or c.kwargs.get("topics"), path):
                self._consume(path, c, _CLIENTS[rp][0], "Kafka", t, "pubsub", rule)
        elif recv.under("pika.BlockingConnection", "aio_pika.connect_robust") or rp.startswith("pika.") and "channel" in rp:
            if n == "basic_publish":
                self._produce(path, c, "pika", "RabbitMQ", self._text(c.kwargs.get("routing_key"), path), None, rule, exchange=self._text(c.kwargs.get("exchange"), path))
            elif n == "basic_consume":
                cb = c.kwargs.get("on_message_callback")
                self._consume(path, c, "pika", "RabbitMQ", self._text(c.kwargs.get("queue") or arg0, path), "queue", rule, handler=cb)
        elif recv.under("redis.Redis", "redis.from_url", "redis.asyncio", "redis.StrictRedis", "ioredis", "redis.createClient") and n in ("publish", "subscribe"):
            tech = "Redis Pub/Sub"
            (self._produce if n == "publish" else self._consume)(path, c, tech, "Redis", self._text(arg0, path), "pubsub", rule)
        # --- JavaScript
        elif rp in ("bullmq.Queue", "bull", "bull.Queue") and n in ("add", "addBulk"):
            self._produce(path, c, _CLIENTS[rp][0], "Redis", self._ctor_text(recv, 0), "queue", rule, job=self._text(arg0, path))
        elif rp in ("bull", "bull.Queue") and n == "process":
            self._consume(path, c, "Bull", "Redis", self._ctor_text(recv, 0), "queue", rule, handler=c.args[-1] if c.args else None)
        elif rp == "kafkajs.Kafka.producer" and n == "send":
            self._produce(path, c, "KafkaJS", "Kafka", self._text(arg0.get("topic") if arg0 is not None else None, path), "pubsub", rule)
        elif rp == "kafkajs.Kafka.consumer" and n == "subscribe":
            ts = [self._text(arg0.get("topic"), path)] if arg0 is not None and arg0.get("topic") else self._many(arg0.get("topics") if arg0 is not None else None, path)
            for t in ts:
                self._consume(path, c, "KafkaJS", "Kafka", t, "pubsub", rule)
        elif recv.under("amqplib.connect", "amqplib/callback_api.connect"):
            if n == "sendToQueue":
                self._produce(path, c, "amqplib", "RabbitMQ", self._text(arg0, path), "queue", rule)
            elif n == "publish":
                self._produce(path, c, "amqplib", "RabbitMQ", self._text(c.args[1] if len(c.args) > 1 else None, path), None, rule, exchange=self._text(arg0, path))
            elif n == "consume":
                self._consume(path, c, "amqplib", "RabbitMQ", self._text(arg0, path), "queue", rule, handler=c.args[1] if len(c.args) > 1 else None)
        # --- Java
        elif recv.under("org.springframework.kafka.core.KafkaTemplate") and n == "send":
            self._produce(path, c, "Spring Kafka", "Kafka", self._text(arg0, path), "pubsub", rule)
        elif recv.under("org.springframework.amqp.rabbit.core.RabbitTemplate") and n in ("convertAndSend", "send"):
            rk = c.args[1] if len(c.args) >= 3 else arg0
            self._produce(path, c, "Spring AMQP", "RabbitMQ", self._text(rk, path), None, rule, exchange=self._text(arg0, path) if len(c.args) >= 3 else None)
        # --- Go
        elif recv.under("github.com/segmentio/kafka-go.NewWriter", "github.com/segmentio/kafka-go.Writer") and n == "WriteMessages":
            self._produce(path, c, "kafka-go", "Kafka", self._go_topic(recv), "pubsub", rule)
        elif recv.under("github.com/segmentio/kafka-go.NewReader", "github.com/segmentio/kafka-go.Reader") and n in ("ReadMessage", "FetchMessage"):
            self._consume(path, c, "kafka-go", "Kafka", self._go_topic(recv), "pubsub", rule)
        elif recv.under("github.com/rabbitmq/amqp091-go", "github.com/streadway/amqp"):
            i = 1 if n.endswith("WithContext") else 0
            if n in ("Publish", "PublishWithContext") and len(c.args) > i + 1:
                self._produce(path, c, "amqp091-go" if "091" in recv.path else "streadway/amqp", "RabbitMQ", self._text(c.args[i + 1], path), None, rule, exchange=self._text(c.args[i], path))
            elif n in ("Consume", "ConsumeWithContext") and len(c.args) > i:
                self._consume(path, c, "amqp091-go" if "091" in recv.path else "streadway/amqp", "RabbitMQ", self._text(c.args[i], path), "queue", rule)

    # ------------------------------------------------------------------ helpers
    def _client(self, path: str, c: Expr, o: Origin) -> None:
        tech, broker = _CLIENTS[o.path]
        env: list[str] = []
        if tech == "Celery":
            broker, env = self._broker(c, path)
        name = c.name if c.name != "default" else tech
        channel = self._text(c.args[0] if c.args else None, path) if tech in ("RQ", "BullMQ", "Bull") else self._text(self._topic_arg(c), path) if tech == "kafka-go" else None
        if o.path == "bullmq.Worker":
            self._consume(path, c, tech, broker, channel, "queue", "ast_import_resolved", handler=c.args[1] if len(c.args) > 1 else None)
            return
        self._f("broker_client", name, tech, path, c, "initialized", channel=channel, broker=broker, kind=None, env_vars=env)
        if o.path in ("kafka.KafkaConsumer", "aiokafka.AIOKafkaConsumer"):       # topics may be given to the constructor
            for a in c.args:
                self._consume(path, c, tech, broker, self._text(a, path), "pubsub", "ast_import_resolved")

    def _topic_arg(self, c: Optional[Expr]) -> Optional[Expr]:
        if c is None:
            return None
        return c.kwargs.get("Topic") or next((a.kwargs.get("Topic") for a in c.args if a.kind == "call" and "Topic" in a.kwargs), None)

    def _go_topic(self, o: Origin) -> Optional[str]:
        return self._text(self._topic_arg(o.call), o.file) if o.call is not None else None

    def _ctor_text(self, o: Origin, i: int) -> Optional[str]:
        return self._text(o.call.args[i], o.file) if o.call is not None and len(o.call.args) > i else None

    def _produce(self, path: str, c: Expr, tech: str, broker: Optional[str], channel: Optional[str], kind: Optional[str], rule: str, **attrs) -> None:
        fnd = self._f("producer", channel, tech, path, c, "operation", rule, channel=channel, broker=broker, kind=kind, known=channel is not None, api=c.name, **attrs)
        self.link("publishes_to", fnd.source.symbol_id, fnd, fnd, channel=channel)

    def _consume(self, path: str, c: Expr, tech: str, broker: Optional[str], channel: Optional[str], kind: Optional[str], rule: str, handler: Optional[Expr] = None) -> None:
        target = self.ctx.function_ref(handler, path) if handler is not None else None
        fnd = self._f("consumer", channel, tech, path, c, "operation", rule, channel=channel, broker=broker, kind=kind, known=channel is not None, api=c.name,
                      handler="<inline>" if handler is not None and handler.kind == "func" else handler.chain if handler is not None else None, handler_symbol=target)
        self.link("consumes", target or fnd.source.symbol_id, fnd, fnd, channel=channel)

    def _job(self, path: str, c: Expr, tech: str, broker: str, queue: Optional[str], func: Optional[Expr], rule: str) -> None:
        target = self.ctx.function_ref(func, path)
        fnd = self._f("producer", func.chain if func is not None and func.chain else queue, tech, path, c, "operation", rule, channel=queue, broker=broker, kind="queue",
                      known=queue is not None, api=c.name, handler_symbol=target)
        self.link("enqueues", fnd.source.symbol_id, target, fnd, channel=queue, task=func.chain if func is not None else None)

    def _celery_send(self, path: str, c: Expr) -> None:
        """``send_email.delay(...)``: only when ``send_email`` resolves to a registered task, or may be one in a Celery file."""
        ref = self.ctx.receiver(c)
        target = self.ctx.function_ref(ref, path)
        task = self.tasks.get(target or "")
        if task is None and not any(i.module.split(".")[0] == "celery" for i in self.ctx.files[path].imports):
            return                                                                # some other object's .delay()
        if task is not None and task.technology != "Celery":
            return
        q = self._text(c.kwargs.get("queue"), path)
        fnd = self._f("producer", ref.chain if ref is not None else None, "Celery", path, c, "operation", "ast_import_resolved" if task else "ast_shape_only",
                      channel=q or (task.attributes["channel"] if task else None), broker=task.attributes["broker"] if task else None, kind="queue", api=c.name, handler_symbol=target if task else None)
        if task is None:
            fnd.resolution = "unresolved"
        self.link("enqueues", fnd.source.symbol_id, target if task else None, fnd, task=ref.chain if ref is not None else None)

    def _beat(self, path: str, v: Expr) -> None:
        for key, entry in v.pairs:
            name = self._text(entry.get("task"), path) if entry.kind == "dict" else None
            known = self.task_names.get(name or "", []) or self.task_names.get((name or "").split(".")[-1], [])
            target = known[0].source.symbol_id if len(known) == 1 else None
            sch = entry.get("schedule") if entry.kind == "dict" else None
            trig = sch.value if sch is not None and sch.kind == "num" else sch.chain if sch is not None and sch.kind == "call" else None
            fnd = self._f("scheduled_task", key or name, "Celery beat", path, entry, "configured", trigger=trig, task_name=name, handler_symbol=target)
            self.link("schedules", fnd, target, fnd, task=name)

    def _pair_channels(self) -> None:
        """Producer -> consumer over the same literal channel of the same broker.  Inferred: two deployments could use
        the same topic name on different clusters, hence the lower-confidence rule."""
        consumers: dict[tuple, list[Finding]] = {}
        for f in self.findings:
            if f.subtype == "consumer" and f.attributes.get("channel"):
                consumers.setdefault((f.attributes["broker"], f.attributes["channel"]), []).append(f)
        for f in [x for x in self.findings if x.subtype == "producer" and x.attributes.get("channel")]:
            for cons in consumers.get((f.attributes["broker"], f.attributes["channel"]), []):
                self.link("delivers_to", f, cons, f, rule="rel_same_literal", channel=f.attributes["channel"])
