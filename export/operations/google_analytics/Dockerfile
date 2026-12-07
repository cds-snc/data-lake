FROM public.ecr.aws/lambda/python:3.14@sha256:b66ec59e69fcbb794f33ed1819eb9a657708cdf03b54a8de83d2598c7d02a155

RUN pip install --no-cache-dir --upgrade "pip==26.2.2"

COPY requirements.txt ${LAMBDA_TASK_ROOT}
RUN pip install -r requirements.txt --target "${LAMBDA_TASK_ROOT}"

COPY main.py ${LAMBDA_TASK_ROOT}

CMD [ "main.handler" ]