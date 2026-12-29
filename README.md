# Hands-on | Building a ReAct agent with Amazon Bedrock, AWS Lambda and AWS Step Functions

[Português (Brasil)](README.pt-BR.md) · **OrderPilot** · AIP-C01 · Skill 2.1.2 · 60–90 min

When you ask an assistant how long delivery usually takes, a shipping policy may be enough. Change the question to “When will **my** package arrive?” and the assistant needs a way to check your order.

**ReAct** stands for reasoning and acting. The model picks a next step, the application runs an allowed tool, and the model uses the result to decide whether to ask for more information or answer. A pending payment, for example, may already explain why an order hasn't shipped.

## Meet OrderPilot

OrderPilot is a small assistant for a fictional store’s support team. You'll play the agent at the desk. Enter an order number and a question in Step Functions, then follow the highlighted path to see which records the assistant checked. The execution view doubles as your interface, so there's no website to deploy.

Try asking about payment alone and then add a question about delivery. Which extra lookup would you expect? Keep that prediction in mind for the first two runs.

## Architecture and permissions

![Who can read an order?](architecture/1-en.png)

**1.** Step Functions invokes the planner Lambda. **2.** The planner sends the question and tool descriptions to Nova Lite through Bedrock Converse. **3.** Step Functions routes a validated request to one of three tool Lambdas. **4.** The selected function reads one field from DynamoDB and returns it to the workflow.

The planner can invoke a model but has no database permissions. Each tool selects a field in code. The tools share table-level read access, so field selection is an application rule. In production, verify the caller owns the order before starting the workflow.

[Optional Mermaid view](architecture/mermaid.md)

## Before you start

- [ ] Sign in to an AWS sandbox in **US East (N. Virginia), us-east-1**. Keep this Region throughout.

- [ ] Check access to Nova Lite v1, CloudShell and the services below, including permissions to create, pass and remove IAM roles and policies.

- [ ] Use fictional data and unused resource names. Execution history can retain inputs and outputs. Stop if a name already exists.

Allow for usage charges. Six short runs should cost well under US$1 at typical on-demand rates. Check [Bedrock](https://aws.amazon.com/bedrock/pricing/) and [Step Functions](https://aws.amazon.com/step-functions/pricing/) pricing before repeating the tests at scale.

## Explore the project

Open [planner.py](code/planner.py) first. The system prompt tells Nova Lite when to ask for more data. The handler checks the proposed order ID and rejects multiple simultaneous requests. Then look at [tools.py](code/tools.py). All three tools run the same code, and the last word in the function name selects the field. Keep the names exactly as shown.

```text
📂 orderpilot/
├── 📂 code/
│   ├── 📄 access.py + planner-policy.json + tools-policy.json → IAM
│   ├── 📄 planner.py → planner.zip → Bedrock Converse
│   └── 📄 tools.py → tools.zip → DynamoDB GetItem
├── 📂 inputs/
│   ├── 📄 item-1001.json … item-1003.json → DynamoDB
│   └── 📄 run-1.json … run-6.json → Step Functions
└── 📄 workflow.json → Amazon States Language
```

[Download orderpilot.zip](https://raw.githubusercontent.com/higorbarbosa/hands-on-bedrock-react-orderpilot/main/orderpilot.zip). Keep the original archive for CloudShell and extract a copy on your computer. Leave both inner ZIPs intact for Lambda. You won't need Git, a local AWS CLI or CloudFormation.

## ☁️ What you'll create

| AWS resource | Name | Purpose |
|---|---|---|
| DynamoDB | OrderPilotOrders | Stores three sample orders. |
| IAM roles | orderpilot-planner-role, orderpilot-tools-role | Separate model access from table access. |
| Lambda | orderpilot-planner | Makes one Converse call per Plan visit. |
| Lambda | orderpilot-get-order, orderpilot-get-payment, orderpilot-get-shipping | Read product, payment or shipping details. |
| Step Functions Standard | OrderPilot212 | Coordinates calls, decisions and retries. |
| IAM | StepFunctions-OrderPilot212-role-… | Generated role and policies for the workflow. |
| CloudWatch Logs | /aws/lambda/orderpilot-… | One log group per tested function. |

## Walkthrough

### 1. Ask Nova Lite without tools

Start in **Amazon Bedrock → Workbench**. Select **Amazon Nova Lite v1** and **On-demand**. You're using an existing model. There is no endpoint to provision. This first test gives us a baseline.

![Nova Lite model selection](images/infra-console-01.png)

Use a new chat and paste the following question in English so you can compare your results with the screenshots.

Order #1001. What is my payment status and when will my package arrive?

![Question before connecting tools](images/infra-console-02.png)

Choose **Run**. Look for a payment confirmation and a specific delivery date. Our response suggested checking with the store. Even a confident guess would be unverifiable at this point.

![Baseline response without order data](images/infra-console-03.png)

### 2. Give the store three orders

Open **DynamoDB → Tables → Create table**. Use `OrderPilotOrders`, partition key `orderId` of type **String**, no sort key and on-demand capacity. String keeps identifiers such as 001 distinct from 1. Choose **Create table**.

![Table and partition key](images/infra-create-04.png)

Wait for **Active**, select the table and choose **Explore table items**.

![Active table](images/infra-console-05.png)

Choose **Create item → JSON view**. Keep **DynamoDB JSON** enabled. The S wrapper means string. Plain JSON is for our later tests.

![Item editor](images/infra-create-06.png)

Replace the whole editor with [item-1001](inputs/item-1001.json) and choose **Create item**. This paid order is in transit.

![Paid order in transit](images/infra-create-07.png)

Repeat with [item-1002](inputs/item-1002.json). Notice the pending payment. This customer should receive an explanation instead of a promised date.

![Pending payment](images/infra-create-08.png)

Save [item-1003](inputs/item-1003.json) separately. Its delivered status will help us distinguish a tool failure from missing data.

![Delivered order](images/infra-create-09.png)

Run **Scan** in Explore items. Verify all three IDs and the exact field names before moving on.

![Three sample orders](images/infra-console-10.png)

### 3. Prepare Lambda permissions in CloudShell

Open CloudShell from the console toolbar. Choose **Actions → Upload file** and upload the outer `orderpilot.zip`. This is the only setup script. It saves you from typing two trust policies by hand.

![Upload in CloudShell](images/infra-console-11.png)

Inspect [access.py](code/access.py) before running it. It trusts Lambda, attaches AWSLambdaBasicExecutionRole for logs and adds an inline policy named LabAccess to each role. Compare the [planner](code/planner-policy.json) and [tool](code/tools-policy.json) permissions. Run once from your home directory.

```bash
mkdir op212 && cd op212 && unzip -q "$HOME/orderpilot.zip" && ls && ls code
python3 code/access.py
```

![Two roles with different permissions](images/infra-console-12.png)

### 4. Create four Lambda functions

In **Lambda → Event Functions → Create function**, choose **Author from scratch**. Start with `orderpilot-get-order`, Python 3.13 and x86_64.

![First tool function](images/infra-create-13.png)

Expand **Additional settings**. Under execution role, choose **Use an existing role** and select `orderpilot-tools-role`. Leaving the default creates another role without our table permission.

![Existing execution role](images/infra-create-14.png)

Review the name and choose **Create Event Function**. You can leave networking at its defaults.

![Function creation summary](images/infra-create-15.png)

Open **Code → Update** and select the ZIP upload option.

![Update menu](images/infra-create-16.png)

Choose **Upload**, select `code/tools.zip` from the extracted folder and save. The ZIP contains lambda_function.py at its root.

![Deploying the tool package](images/infra-create-17.png)

Check **Runtime settings → Edit**. Confirm **Python 3.13** and `lambda_function.lambda_handler`. If you see “Cannot find module 'index'”, check for a leftover Node.js runtime.

![Python runtime and handler](images/infra-create-18.png)

Repeat the same steps for `orderpilot-get-payment` and `orderpilot-get-shipping`, using the same role and tools.zip. For `orderpilot-planner`, switch **both** to `orderpilot-planner-role` and `code/planner.zip`. Under **Configuration → General configuration → Edit**, set the planner timeout to **20 seconds** to allow time for inference.

![Planner timeout](images/infra-create-19.png)

In **Configuration → Permissions**, check that the planner has `bedrock:InvokeModel`. This permission covers the Converse call in planner.py.

![Planner access to Bedrock](images/infra-console-20.png)

Switch to a tool and look for `dynamodb:GetItem`. If you see model access here, correct the execution role before testing.

![Tool access to DynamoDB](images/infra-console-21.png)

### 5. Test each function separately

Open **Test** on orderpilot-get-order. Create an unsaved test event containing only `{"orderId":"1001"}` and run it.

![Test event for order 1001](images/infra-console-22.png)

Expand **Details**. Look for **Headphones**. Getting just the product is intentional.

![Product response](images/infra-verify-23.png)

Test orderpilot-get-payment with `{"orderId":"1002"}`. The screenshot shows the logs. Scroll to **Response** and verify **PENDING**. A green execution banner alone can't confirm the value.

![Payment function logs](images/infra-verify-24.png)

Test orderpilot-get-shipping with order 1001 again. Compare the January 12 estimate with your table.

![Shipping estimate](images/infra-verify-25.png)

For orderpilot-planner, paste [run-1.json](inputs/run-1.json). Find `action` and `toolUse` in the expanded output. Our model requested get_payment. The planner stops there because the workflow will run the tool.

![First planner response](images/infra-verify-26.png)

### 6. Connect the steps

Open **Step Functions → Get started** or choose **State machines → Create state machine** if you've used it before.

![Step Functions home](images/infra-console-27.png)

Choose **Create your own** to start with an empty workflow.

![Blank workflow](images/infra-create-28.png)

Name it `OrderPilot212`. Choose **Standard** so you can open the execution history and inspect each step.

![Standard workflow](images/infra-create-29.png)

Switch the query language from **JSONata** to **JSONPath**. The workflow uses JSONPath fields such as ResultPath and Choices with Variable.

![Query language selector](images/infra-create-30.png)

Open [workflow.json](workflow.json) in a text editor. Replace all four `ACCOUNT_ID` placeholders with your 12-digit account ID without hyphens. Paste the entire definition into **Code**. Check that the four Lambda ARNs match your functions. Keep your edited copy private.

![Workflow definition and stop conditions](images/infra-create-31.png)

Under **Config**, select **Create new role**. Step Functions needs its own permission to invoke the four functions.

![Workflow execution role](images/infra-create-32.png)

Choose **Create**. Review the proposed permissions, including the Lambda resources, before confirming.

![Generated policies](images/infra-create-33.png)

Open the role link and note its name and the customer-managed policies created with it for cleanup. Return to **OrderPilot212**.

![State machine ready to run](images/infra-verify-34.png)

### 7. Compare one lookup with two

Choose **Start execution**. Use a unique name for each run, replace the input with [run-1](inputs/run-1.json) and confirm. In **Output**, compare `answer` with `trace`. Our final payment test used get_payment once and visited Plan twice, first to choose the tool and then to answer.

![Payment only, op-payment-v2](images/infra-verify-35.png)

Now start a new execution with [run-2](inputs/run-2.json). This is the question from the Workbench. Follow the highlighted path before reading the answer.

![Combined request in Step Functions](images/infra-verify-36.png)

Open the execution output. Our answer confirmed payment and gave January 12 as the expected arrival date.

![Answer for order 1001](images/infra-verify-37.png)

Check the individual steps. We saw three visits to Plan. The trace records tool results returned to the planner, so you can verify the facts without guessing why the model chose a particular phrase.

![Evidence for the two lookups](images/infra-verify-38.png)

![How the combined request reached an answer](architecture/2-en.png)

**1.** Plan proposes an action. **2.** Route selects Payment. **3.** PAID returns through Observe to Plan. **4.** The next choice leads to Shipping. **5.** Its result returns for one last model call. **6.** Route sends finish to Answer. The model can vary its choices, even at temperature zero.

### 8. What if the order hasn't shipped?

Run [run-3](inputs/run-3.json) for 1002. Pending payment explained the delay after a single lookup. Check that your assistant avoids promising a date.

![Payment pending](images/infra-verify-39.png)

Use [run-4](inputs/run-4.json) to look up the product for 9999. The tool returned ORDER_NOT_FOUND and the assistant asked for the correct number. Retrying the same ID wouldn't fix it.

![Unknown order](images/infra-verify-40.png)

### 9. Simulate a temporary failure

Run [run-5](inputs/run-5.json). With `simulateFailure` set to true, any selected tool returns TEMPORARILY_UNAVAILABLE before reading DynamoDB. Bedrock is still available. Our model checked payment first even though the question was about shipping.

![Simulated tool failure](images/infra-verify-41.png)

Count Payment and Plan in the event history. We saw three Payment attempts and only one Plan. The workflow already knows which action to repeat.

![Two waits between three attempts](images/infra-verify-42.png)

Inspect `retries.count` and `outcome.status`. **Succeeded** means the workflow finished as designed. **LIMIT_REACHED** tells the application it has no delivery answer to show.

![Controlled stop after three failures](images/infra-verify-43.png)

![Retry path without further inference](architecture/3-en.png)

**1.** Plan chooses Payment. **2.** Check tool detects the error. **3.** Count failures increments the counter. **4.** Below three, wait one second and route to the same tool. **5.** At three, stop. A separate safeguard in Observe stops a third successive tool round before sending its result back to Plan.

Run [run-6](inputs/run-6.json) with the same order and question, this time without the flag. Our model checked payment and then shipping.

![Normal execution restored](images/infra-verify-44.png)

Verify **Delivered January 6** against the table. We changed only the flag, so the record was there all along.

![Delivered order confirmed](images/infra-verify-45.png)

Our history includes two exploratory runs. In op-payment the model also checked shipping, so we narrowed the system prompt and repeated the test as op-payment-v2. In op-delivered we tried different wording. Focus on the six inputs above when comparing your own runs.

![Execution history including exploratory runs](images/infra-verify-46.png)

## Troubleshooting

- **REVIEW** — Open the last Task and inspect `fault` if present. Check Region, role and timeout. The planner also routes unexpected tool requests or a mismatched order number to Review. This lab marks the case for review without notifying anyone.

- **ValidationException** — Check that orderId is a String in DynamoDB. Use typed DynamoDB JSON only for items and plain JSON for execution inputs.

## Cleanup

Wait for all executions to finish. In **Step Functions → State machines**, select OrderPilot212, choose **Actions → Delete** and confirm the name.

![Delete OrderPilot212](images/infra-cleanup-47.png)

In **Lambda**, filter by `orderpilot-`. Select only the planner and the three functions you created.

![Four selected functions](images/infra-cleanup-48.png)

Choose **Actions → Delete**. Verify the four names again and confirm. The log groups have their own lifecycle.

![Confirm function deletion](images/infra-cleanup-49.png)

In **DynamoDB → Tables**, delete OrderPilotOrders. Skip the optional backup for this fictional dataset.

![Delete the test table](images/infra-cleanup-50.png)
1. In **CloudWatch → Log groups**, delete the four groups named /aws/lambda/ followed by each function name.
2. In **IAM → Roles**, delete the two orderpilot roles and the exact Step Functions role you recorded. Their inline policies go with them. Leave AWS-managed policies intact.
3. In **IAM → Policies**, delete only the customer-managed policies created for that workflow after verifying zero attachments. Our names began with LambdaInvokeScopedAccessPolicy and XRayAccessPolicy. Compare the complete suffixes with your notes.
4. In CloudShell, inspect the lab directory and remove only the files you added. If you created the empty directory as instructed, run `cd "$HOME" && rm -ri op212 orderpilot.zip` and review each prompt.

Refresh the six lists above. We used CloudShell for the final count. Each zero means that no matching lab resource remained in that category.

![Final resource checks](images/infra-cleanup-51.png)

## Exam tip

When a question mentions tool use, identify who authorizes and executes the operation. Here, Nova Lite proposes a tool, the planner validates the request and Step Functions invokes the Lambda. A temporary tool error can be retried independently of model inference.

## Recap and conclusion

The question about order 1001 stayed the same from the Workbench to the combined run. What changed was the evidence the assistant could use. You can now trace both parts of its answer back to a database field.

Order 1003 illustrates a different design choice. Let the model decide which fact it needs, then let the workflow enforce a predictable stopping point. When the lookup fails, the support agent knows that the status is still unknown and can follow up instead of passing on a guess.

[Bedrock tool use](https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use-inference-call.html) · [Step Functions & Lambda](https://docs.aws.amazon.com/step-functions/latest/dg/connect-lambda.html)
