"""Run once in AWS CloudShell with python3 access.py."""
import boto3
import json
import pathlib

iam = boto3.client('iam')
account = boto3.client('sts').get_caller_identity()['Account']
log_policy = 'arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole'
for purpose in ['tools', 'planner']:
    role = 'orderpilot-' + purpose + '-role'
    statement = {'Effect': 'Allow', 'Principal': {'Service': 'lambda.amazonaws.com'},
                 'Action': 'sts:AssumeRole'}
    policy = pathlib.Path('code', purpose + '-policy.json').read_text()
    iam.create_role(RoleName=role, AssumeRolePolicyDocument=json.dumps({
        'Version': '2012-10-17', 'Statement': [statement]}))
    iam.attach_role_policy(RoleName=role, PolicyArn=log_policy)
    iam.put_role_policy(RoleName=role, PolicyName='LabAccess',
                        PolicyDocument=policy.replace('ACCOUNT_ID', account))
    print(role, json.loads(policy)['Statement'][0]['Action'], '+ CloudWatch Logs')
