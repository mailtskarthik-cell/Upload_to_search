import json
import os
import urllib.parse

import boto3
import urllib3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

REGION = os.environ.get('AWS_REGION', 'us-east-2')
HOST = os.environ['OPENSEARCH_ENDPOINT'].rstrip('/')
INDEX = os.environ.get('OPENSEARCH_INDEX', 'mygoogle')

http = urllib3.PoolManager()
session = boto3.Session()
s3 = boto3.client('s3')


def opensearch_request(method, path, body=None):
    """Send a SigV4-signed request to the OpenSearch domain."""
    url = HOST + path
    data = json.dumps(body) if body is not None else None
    request = AWSRequest(method=method, url=url, data=data,
                         headers={'Content-Type': 'application/json'})
    SigV4Auth(session.get_credentials(), 'es', REGION).add_auth(request)
    response = http.request(method, url, body=data, headers=dict(request.headers))
    return response.status, response.data.decode('utf-8')


# Lambda execution starts here: runs for each text file written by pdftotxt.
# The file's first three lines are title, author and date; the rest is the body.
def handler(event, context):
    for record in event['Records']:
        bucket = record['s3']['bucket']['name']
        key = urllib.parse.unquote_plus(record['s3']['object']['key'])
        print('Indexing', bucket, key)

        text = s3.get_object(Bucket=bucket, Key=key)['Body'].read().decode('utf-8', errors='replace')
        lines = text.splitlines()

        title = lines[0] if len(lines) > 0 else key
        author = lines[1] if len(lines) > 1 else ''
        date = lines[2] if len(lines) > 2 else ''
        body_lines = lines[3:]
        summary = body_lines[1] if len(body_lines) > 1 else (body_lines[0] if body_lines else '')

        document = {
            'Title': title,
            'Author': author,
            'Date': date,
            'Body': '\n'.join(body_lines),
            'Summary': summary,
        }
        doc_id = urllib.parse.quote(key, safe='')
        status, response = opensearch_request('PUT', '/' + INDEX + '/_doc/' + doc_id, document)
        print('OpenSearch response:', status, response)
        if status >= 300:
            raise RuntimeError('Indexing ' + key + ' failed with status ' + str(status))
