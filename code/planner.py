"""Step Functions owns the conversation. Each invocation makes one Converse call."""
import re
import boto3
from botocore.config import Config

client = boto3.client('bedrock-runtime', config=Config(
    connect_timeout=2, read_timeout=12, retries={'total_max_attempts': 1}))
DESCRIPTIONS = {
    'get_order': 'Look up the product name only.',
    'get_payment': 'Check payment status. Pending payment prevents dispatch.',
    'get_shipping': 'Look up delivery status and the estimated delivery date.'
}
TOOLS = [{'toolSpec': {'name': name, 'description': description,
          'inputSchema': {'json': {'type': 'object', 'properties': {
              'orderId': {'type': 'string', 'description': 'Numeric order ID without #'}},
              'required': ['orderId']}}}} for name, description in DESCRIPTIONS.items()]
SYSTEM = """You help a store employee. Answer in the language of the question.
Use only the tools for order facts. Only retrieve facts explicitly requested.
For payment-only questions, call get_payment once and answer immediately.
For a combined payment and delivery question, first call get_payment, then
get_shipping if paid. Do not look up the product unless asked. Request ONE tool at a time. For questions
about dispatch delays, check payment first. If payment is pending explain that
without promising a date. Never repeat a successful lookup. For ORDER_NOT_FOUND,
ask for the correct order number. Do not invent dates. Once you have all the
requested facts, answer briefly without any internal reasoning."""


def lambda_handler(event, context):
    key = event['orderId']
    history = event.get('messages', [{'role': 'user', 'content': [
        {'text': 'Order #' + key + '. ' + event['question']}]}])
    trace = event.get('trace', [])
    if 'observation' in event:
        result = event['observation']
        trace.append({'tool': event['action'], 'result': result})
        history.append({'role': 'user', 'content': [{'toolResult': {
            'toolUseId': event['toolUseId'], 'content': [{'json': result}]}}]})
    response = client.converse(modelId='amazon.nova-lite-v1:0', messages=history,
        system=[{'text': SYSTEM}], toolConfig={'tools': TOOLS},
        inferenceConfig={'temperature': 0, 'maxTokens': 400})
    reply = response['output']['message']
    calls = [part['toolUse'] for part in reply['content'] if 'toolUse' in part]
    if response['stopReason'] == 'end_turn' and not calls:
        answer = ' '.join(p['text'] for p in reply['content'] if 'text' in p)
        answer = re.sub(r'<thinking>.*?</thinking>', '', answer, flags=re.S).strip()
        if answer and '<thinking' not in answer and '</thinking' not in answer:
            return {'action': 'finish', 'answer': answer, 'trace': trace}
    if response['stopReason'] != 'tool_use' or len(calls) != 1:
        return {'action': 'review', 'trace': trace}
    call = calls[0]
    if call['name'] not in DESCRIPTIONS or call['input'].get('orderId') != key:
        return {'action': 'review', 'trace': trace}
    tool_message = {'role': 'assistant', 'content': [{'toolUse': call}]}
    return {'orderId': key, 'question': event['question'], 'messages': history + [tool_message],
            'trace': trace, 'action': call['name'], 'toolUseId': call['toolUseId'],
            'retries': {'count': 0}, 'simulateFailure': event.get('simulateFailure', False)}
