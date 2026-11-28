#!/usr/bin/env bash
# Chapter 28: the deploy gate. It runs first in gateway-deploy.yml; the deploy job starts only if every rule holds.
#
# Why a script: this repository is private on GitHub Free, where environments with required reviewers and branch
# protection are not available. On GitHub Team or Enterprise, put the deploy job in an environment with required
# reviewers and protect main; keep these rules as well, they cost nothing.
#
#   1. the run started from main                       (the identity pool refuses any other ref too)
#   2. the person who started it is a listed approver  (repository variable DEPLOY_APPROVERS, logins with spaces)
#   3. they typed "deploy" and gave a reason
#   4. the last change to the gateway came through a merged pull request, not a direct push
#   5. gateway-checks passed on that change, on main
#   6. TWO_PERSON_RULE=true: the pull request was approved by someone other than its author, and the person
#      starting the deploy is not its author either (a team of one sets it to false, and the gate says so)
set -uo pipefail   # not -e: every rule runs and prints, then the gate decides
cd "$(dirname "$0")/../../.."
REPO=${GITHUB_REPOSITORY:?}
fail=0
rule() { if [ "$1" = 0 ]; then echo "  PASS  $2"; else echo "  FAIL  $2${3:+: $3}"; fail=1; fi; }

echo "The deploy gate for ${GITHUB_SHA::12}, started by $GITHUB_ACTOR"
[ "$GITHUB_REF" = refs/heads/main ]; rule $? "1. started from main" "$GITHUB_REF"
echo " ${DEPLOY_APPROVERS:-} " | grep -q " $GITHUB_ACTOR "; rule $? "2. $GITHUB_ACTOR is a listed approver" \
  "add the login to the repository variable DEPLOY_APPROVERS"
{ [ "${CONFIRM:-}" = deploy ] && [ -n "${REASON// /}" ]; }; rule $? "3. confirmed with a reason" "type deploy and a reason"

change=$(git log -1 --format=%H -- deploy/gcp/gateway compose/litellm/fern_guard.py versions.env)
echo "  the last change to the gateway: ${change::12} $(git log -1 --format=%s "$change")"
pr=$(gh api "repos/$REPO/commits/$change/pulls" --jq '[.[] | select(.merged_at != null)][0].number // empty')
[ -n "$pr" ]; rule $? "4. it came through a merged pull request${pr:+ (#$pr)}" "it was pushed straight to main"
ok=$(gh api "repos/$REPO/actions/workflows/gateway-checks.yml/runs?head_sha=$change&status=success&branch=main" \
  --jq '.total_count')
[ "${ok:-0}" -gt 0 ]; rule $? "5. gateway-checks passed on it, on main" "wait for the checks on main, or fix them"

if [ "${TWO_PERSON_RULE:-true}" = true ]; then
  if [ -n "$pr" ]; then
    author=$(gh api "repos/$REPO/pulls/$pr" --jq .user.login)
    approved=$(gh api "repos/$REPO/pulls/$pr/reviews" --jq \
      "[.[] | select(.state == \"APPROVED\" and .user.login != \"$author\")] | length")
    [ "$approved" -gt 0 ]; rule $? "6a. #$pr approved by someone other than its author" "no approval from a second person"
    [ "$GITHUB_ACTOR" != "$author" ]; rule $? "6b. the deploy is started by someone other than the author" \
      "$GITHUB_ACTOR wrote #$pr"
  else
    rule 1 "6. two people" "no pull request to look at"
  fi
else
  echo "  SKIP  6. two people: TWO_PERSON_RULE is false (a team of one; set it to true when a second person joins)"
fi

{
  echo "### Deploy gate"
  echo "- started by $GITHUB_ACTOR, reason: ${REASON:-}"
  echo "- the last gateway change: ${change::12}${pr:+, pull request #$pr}"
  echo "- two-person rule: ${TWO_PERSON_RULE:-true}"
  echo "- result: $([ $fail = 0 ] && echo passed || echo REFUSED)"
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
[ $fail = 0 ] && echo "the gate is open" || { echo "the gate is closed: nothing was deployed"; exit 1; }
