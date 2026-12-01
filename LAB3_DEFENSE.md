# Laboratory Work #3 — Defense Guide

## 1. Цель и краткое выступление

В третьей лабораторной работе я контейнеризировал GameHub из второй лабораторной и развернул его в Kubernetes с помощью Minikube. GameHub включает семь бизнес-микросервисов, API Gateway, MSSQL и RabbitMQ. Для приложений подготовлены отдельные Dockerfiles, для локального запуска — Docker Compose, для оркестрации — Kubernetes manifests. Конфигурация вынесена в ConfigMap и Secret. Для всех Deployment настроены проверки состояния и ограничения ресурсов. На примере Order Service продемонстрированы горизонтальное масштабирование и автоматическое восстановление Pod. Работоспособность проверена реальными API-запросами, логами, трассировкой Langfuse и интеграционным тестом.

## 2. Последовательность демонстрации

Команды выполняются из корня репозитория в PowerShell. Предполагается, что Minikube уже запущен, а приложение развернуто.

### Docker и структура проекта

Показать `docker/auth.Dockerfile`, `docker/gateway.Dockerfile`, `.dockerignore`, `docker-compose.yml`. Объяснить порядок COPY и RUN, slim-образ, непривилегированного пользователя, отдельные образы и передачу конфигурации при запуске.

### Состояние Kubernetes

```powershell
kubectl get nodes
kubectl get pods -n gamehub
kubectl get deployments -n gamehub
kubectl get services -n gamehub
kubectl get pvc -n gamehub
```

Ожидаемое состояние развернутого проекта: 10 Deployment, 12 Pod, все готовы; Order Service — 3/3; Gateway — NodePort 30080; внутренние сервисы — ClusterIP; MSSQL PVC — Bound, 5Gi.

### Конфигурация, probes и ресурсы

```powershell
kubectl get configmap -n gamehub
kubectl get secrets -n gamehub
kubectl describe secret gamehub-secrets -n gamehub
kubectl describe deployment order-service -n gamehub
```

Показать 54 параметра ConfigMap, 9 параметров Secret (без значений), три реплики Order Service, liveness/readiness/startup probes, requests и limits.

Для проверки всех Deployment:

```powershell
$deployments = (kubectl get deployments -n gamehub -o json | ConvertFrom-Json).items
$deployments | ForEach-Object {
    $d = $_
    foreach ($c in $d.spec.template.spec.containers) {
        [PSCustomObject]@{
            Deployment = $d.metadata.name
            Replicas = $d.spec.replicas
            Liveness = ($null -ne $c.livenessProbe)
            Readiness = ($null -ne $c.readinessProbe)
            Startup = ($null -ne $c.startupProbe)
            CPU_Request = $c.resources.requests.cpu
            RAM_Request = $c.resources.requests.memory
            CPU_Limit = $c.resources.limits.cpu
            RAM_Limit = $c.resources.limits.memory
        }
    }
} | Format-Table -AutoSize
```

### API и интерфейс

В отдельном терминале:

```powershell
kubectl port-forward -n gamehub svc/gateway 30080:8000
```

Открыть `http://localhost:30080/ui/`, `http://localhost:30080/docs`. В основном терминале:

```powershell
Invoke-RestMethod http://localhost:30080/services/status | ConvertTo-Json -Depth 10
Invoke-RestMethod http://localhost:30080/api/games | ConvertTo-Json -Depth 10
```

Показать семь сервисов со статусом ok и реальные данные каталога. При необходимости выполнить покупку от нового пользователя, показать заказ, библиотеку и уведомление. Использовать именно порт 30080, чтобы не перепутать Kubernetes с локальным приложением на 8000.

### Масштабирование и восстановление

```powershell
kubectl scale deployment/order-service -n gamehub --replicas=1
kubectl rollout status deployment/order-service -n gamehub
kubectl get pods -n gamehub -l app=order-service
kubectl scale deployment/order-service -n gamehub --replicas=3
kubectl rollout status deployment/order-service -n gamehub
kubectl get pods -n gamehub -l app=order-service
```

Затем удалить один Pod:

```powershell
$pod = kubectl get pods -n gamehub -l app=order-service -o jsonpath='{.items[0].metadata.name}'
kubectl delete pod -n gamehub $pod
kubectl get pods -n gamehub -l app=order-service -w
```

Дождаться нового Pod со статусом 1/1 Running, нажать Ctrl+C. Объяснить, что ReplicaSet поддерживает необходимое число реплик, а Service направляет трафик к готовым endpoint.

### Логи и события

```powershell
kubectl logs -n gamehub deployment/gateway --tail=30
kubectl logs -n gamehub -l app=order-service --since=10m --tail=100 --prefix=true
```

Для RabbitMQ открыть второй port-forward:

```powershell
kubectl port-forward -n gamehub svc/rabbitmq 15673:15672
```

Показать панель `http://localhost:15673`, очереди и DLQ. Ноль сообщений в очереди может означать, что они уже обработаны, но сам по себе не доказывает успешную доставку. Доказательство — события потребителей, состояние библиотеки и уведомлений и общий trace Langfuse.

### Интеграционный тест

```powershell
$env:RUN_INTEGRATION_TESTS = '1'
$env:INTEGRATION_GATEWAY_URL = 'http://localhost:30080'
.\.venv\Scripts\python.exe -m pytest tests/integration/test_purchase_flow.py -v
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:INTEGRATION_GATEWAY_URL
```

Тест требует опубликованную игру и создаёт тестовые записи. Уже полученный результат: 1 passed in 4.44s (1 декабря 2026 года).

## 3. Теория и вопросы преподавателя

### Что такое Docker и чем он отличается от виртуальной машины?

Docker позволяет упаковать приложение и зависимости в образ. Контейнер — запущенный экземпляр образа, изолированный на уровне процессов, файловой системы и сети. Контейнеры используют ядро ОС хоста (для Linux-контейнеров в Docker Desktop — ядро Linux-VM), тогда как обычная виртуальная машина имеет собственную гостевую ОС. Поэтому контейнеры обычно легче и быстрее запускаются.

### Что такое Dockerfile, image, container, registry?

Dockerfile — инструкция сборки. Image — шаблон файловой системы и метаданных запуска. Container — выполняющийся экземпляр образа. Registry — хранилище образов. В GameHub отдельные Dockerfiles для семи бизнес-сервисов и Gateway, а Minikube получает локально собранные образы через image load.

### Как оптимизированы Dockerfiles?

Используется slim-базовый образ, очистка кэша пакетного менеджера, установка зависимостей перед копированием часто изменяемого кода, ограничение build context через .dockerignore. В проверенных Auth и Gateway приложение запускается от appuser, а не root. Конфигурация и секреты передаются при запуске. CMD запускает Uvicorn.

### Зачем Docker Compose?

Compose описывает многоконтейнерное приложение, общую сеть, порты, переменные окружения, зависимости и тома. Удобен для локальной разработки. В проекте MSSQL и RabbitMQ имеют named volumes; depends_on с service_healthy помогает организовать запуск зависимых приложений. Compose не является полноценным кластерным оркестратором Kubernetes.

### Что такое Kubernetes и Minikube?

Kubernetes управляет контейнерными workload на основе декларативного желаемого состояния. Control plane принимает манифесты, хранит состояние, запускает контроллеры и scheduler. Scheduler выбирает узел, kubelet обеспечивает запуск контейнеров на узле через container runtime. Minikube предоставляет локальный кластер для разработки и обучения. В данном проекте один узел, поэтому отказоустойчивость на уровне узлов не демонстрируется.

### Что такое Pod?

Минимальная единица развёртывания Kubernetes. Один или несколько контейнеров Pod разделяют сетевое пространство и могут использовать общие volumes. В GameHub один основной контейнер на Pod. Pod имеет собственный IP, который может измениться после пересоздания.

### Deployment и ReplicaSet?

Deployment описывает желаемое состояние приложения, шаблон Pod, число реплик и стратегию обновления. ReplicaSet поддерживает указанное число Pod. Deployment управляет ReplicaSet, включая rolling update. При удалении одного Pod Order Service контроллер создаёт новый, чтобы вернуть число реплик к трём.

### Service, ClusterIP, NodePort и DNS?

Service — стабильная точка доступа к набору Pod, выбранных по labels. ClusterIP доступен внутри кластера; NodePort открывает порт на узле. DNS позволяет обращаться к `order-service:8004` независимо от IP конкретного Pod. Gateway имеет NodePort 30080, внутренние сервисы — ClusterIP. Port-forward создаёт временный локальный туннель и не является заменой NodePort в архитектуре.

### Как работает балансировка?

Service направляет соединения к готовым endpoint соответствующего приложения. Три реплики Order Service имеют одинаковый интерфейс и используют общую БД этого сервиса. Не следует утверждать, что каждый HTTP-запрос гарантированно попадёт на следующую реплику: соединения могут переиспользоваться.

### ConfigMap и Secret?

ConfigMap хранит несекретные параметры, Secret — пароли, токены и ключи. В приложениях используются envFrom, у инфраструктуры — secretKeyRef. Значения Secret в base64 не являются зашифрованными; для production необходимы RBAC и защита хранилища. Реальный secret.yaml не публикуется. Изменение переменных окружения обычно требует пересоздания Pod.

### Liveness, readiness и startup probe?

Startup проверяет первоначальный запуск; до её успеха liveness и readiness не выполняются. Liveness определяет необходимость перезапуска контейнера. Readiness определяет готовность принимать трафик и сама по себе не перезапускает контейнер. У FastAPI используются /health и /ready, у MSSQL — SQL-запрос SELECT 1 и TCP-проверка, у RabbitMQ — проверка AMQP-порта.

### Requests и limits?

Requests учитываются scheduler при размещении Pod. CPU limit ограничивает доступное процессорное время (throttling); превышение memory limit может вызвать OOMKilled. Для приложений request 100m CPU и 128Mi RAM, limit 500m и 512Mi. 100m означает 0,1 CPU. MSSQL имеет большие требования: 500m/2 CPU и 2Gi/3Gi RAM. Эти значения — настройки, а не измеренное потребление.

### PersistentVolume и PersistentVolumeClaim?

PV представляет хранилище, PVC — запрос приложения на него. `mssql-data` запрашивает 5Gi с ReadWriteOnce и подключается к `/var/opt/mssql`. Данные могут пережить пересоздание Pod при сохранении тома. PVC не является резервной копией. Kubernetes RabbitMQ в данном проекте не имеет PVC, поэтому его данные не гарантированно сохраняются после пересоздания Pod.

### Горизонтальное и вертикальное масштабирование?

Горизонтальное — изменение числа экземпляров; вертикальное — изменение ресурсов экземпляра. В GameHub Order Service масштабируется вручную командой kubectl scale с одного до трёх Pod. HPA автоматически менял бы число реплик по метрикам, но не реализован и заданием не требуется.

### Что произойдёт при падении сервиса?

Kubernetes перезапускает контейнер или создаёт замену Pod в зависимости от типа сбоя. Не готовые экземпляры исключаются из обычного трафика. При недоступности зависимости Gateway может вернуть 503 или 504. Масштабирование Order уменьшает зависимость от одного экземпляра, но MSSQL, RabbitMQ, Gateway и остальные одиночные компоненты остаются потенциальными точками отказа.

### Как взаимодействуют сервисы?

Синхронно через HTTP: Order запрашивает Catalog для получения информации об игре. Асинхронно через RabbitMQ: Auth публикует user.registered, Order публикует order.completed, Review публикует review.created. Library и Notification получают события независимо. Retry и DLQ помогают ограничивать повторную обработку ошибок, а идемпотентность снижает риск дублирования. Между коммитом БД и публикацией события остаётся окно отказа; возможное улучшение — Transactional Outbox.

### Что даёт Langfuse?

Trace объединяет операции одного распределённого сценария; span описывает отдельную операцию и её длительность, event фиксирует событие. Request ID идентифицирует запрос, Correlation ID связывает связанные операции. В проекте контекст трассировки передаётся по HTTP и RabbitMQ. В выгрузке от 27 ноября есть 306 observations Kubernetes в 56 trace. Покупка: Gateway 201 за 224 ms, Catalog 200, публикация order.completed и два успешных потребителя с первой попытки. Это функциональная трассировка, не нагрузочный тест.

### Чем подтверждена работоспособность?

Все 12 Pod готовы; семь бизнес-сервисов возвращают ok. ConfigMap и Secret созданы. Все 10 Deployment имеют три вида probes и requests/limits. Каталог возвращает реальные данные. Логи Gateway содержат HTTP 200, request_id и correlation_id. Проверены масштабирование до трёх реплик, автоматическое восстановление и интеграционный тест покупки — 1 passed in 4.44s. Тест проверяет также повторную покупку с HTTP 409.

## 4. Вывод

Контейнеризация обеспечивает воспроизводимую упаковку приложения, а Kubernetes управляет его запуском, доступностью, конфигурацией и масштабированием. Реализованы требования лабораторной, включая демонстрацию API, логов, scaling и self-healing. Решение предназначено для учебного локального кластера, а не для гарантированной production high availability.
