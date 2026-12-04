import json


def handler(event, context):
    name = event.get("name", "world")
    body = json.dumps({"message": f"Hello, {name}!"})
    return {"statusCode": 200, "body": body}
