"""Deploy this file as lambda_function.py in each of the three read-only functions."""
import boto3

TABLE = boto3.resource('dynamodb').Table('OrderPilotOrders')
FIELDS = {'order': 'item', 'payment': 'payment', 'shipping': 'shipping'}


def lambda_handler(event, context):
    tool = context.function_name.split('-')[-1]
    key = event['orderId']
    if event.get('simulateFailure'):
        return {'error': 'TEMPORARILY_UNAVAILABLE'}
    result = TABLE.get_item(Key={'orderId': key}, ConsistentRead=True,
                            ProjectionExpression='#f',
                            ExpressionAttributeNames={'#f': FIELDS[tool]})
    if 'Item' not in result:
        return {'error': 'ORDER_NOT_FOUND'}
    return {'orderId': key, FIELDS[tool]: result['Item'][FIELDS[tool]]}
