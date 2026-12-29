# Watches the daily job on GitHub from outside (design.md §7.5). GitHub switches off the
# schedule of a public repository after 60 days without activity, and then no reminder comes.

# The email address is added by hand in the AWS console, because this repository is public.
resource "aws_sns_topic" "alerts" {
  name = "bprs-${local.env}-alerts"
}

resource "aws_cloudwatch_metric_alarm" "daily_job" {
  alarm_name        = "bprs-${local.env}-daily-job-missing"
  alarm_description = "The daily job on GitHub has not finished for several days. Look at github.com/Arrofi07/bprs-data-platform/actions: if the workflow 'Checks and build' is disabled, enable it."

  # The job sends the number 1 at its end. Days without it count as bad.
  # CloudWatch looks back further than 3 days, so the email comes after about 5 days.
  namespace           = "BPRS"
  metric_name         = "DailyJobFinished"
  statistic           = "Sum"
  period              = 86400 # one day
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"

  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn] # also says when it works again
}
