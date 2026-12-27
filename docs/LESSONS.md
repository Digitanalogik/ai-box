# What we have learned

The lessons that hold beyond one task, from all studies up to LB2. Each one cost us an error, a failed run or a review. The links lead to the evidence.

**Use it like this.** Read the part that matches your change before you start. When a slice teaches something that the next one needs, add it here in two sentences, or sharpen the lesson that is already there. Leave out how we got to it.

## Evidence

1. **A run that passed still has to be read.** Seven of the first fourteen problems with Claude Code were found while every test passed. Three of them stood in the numbers of runs that had ended well. [Study](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
2. **Settle against a counter you do not control.** The host's token counts became trustworthy when they had to equal the model service's own counters, for cut calls too. [Live round](results/live-round-2026-12-18.md#usage-settled-against-the-providers-own-counters)
3. **Zero lost events does not mean that everything was seen.** In an [early audit](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/audit/EXTERNAL-AUDIT-FABLE.md) the gateway blocked every planted key, the collector missed some of them, and the runs still counted as complete. Do known actions and check that each one appears. Our probe has 19 such actions and one known blind spot. [Live round](results/live-round-2026-12-18.md#how-precise-the-sensor-is)
4. **A control must prove that it was triggered.** One of ours asked the model to print a secret. The model did not do it, and the control "passed" without testing anything. [Study](results/claude-code-study-2026-12-22.md#7-breaking-it-on-purpose)
5. **Say what each piece of evidence does not show.** The sensor sees that a program was started, not that it succeeded. A failed check says what is wrong, not why: in LB2, four different mistakes fail the same two checks. [Sensor limits](architecture.md#what-the-live-trace-can-establish) · [LB2](results/lb2-study-2026-12-24.md#every-failure)
6. **Without a network is not yet independent.** The verifier ran the agent's code in the Python process that decided on the result, and three of four simple tricks got past its guards. Only results compared elsewhere, with expected values that the code never sees, settle it (P2.7).
7. **Check a statement about data against the data.** A study said that no evidence holds the client's words. The published file did. [Study, row 18](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)

## Isolation

8. **Remove the network device instead of filtering it.** Rules can be wrong or incomplete. A missing device cannot. Mask it before the first boot. The VM still has a channel to Incus on the host, which only root in the VM can use. [Live round](results/live-round-2026-12-18.md#setup)
9. **gVisor is affordable, and its sensor almost free.** A `git` and `pytest` workload took 1.75 times as long as with `runc`. The sensor added 5 % to plain gVisor. [D1 experiment](results/d1-gvisor-spike-2026-12-16.md)
10. **Limits count differently under gVisor.** `--pids-limit` also counts gVisor's own tasks, and reaching it kills the whole sandbox. Set `nproc` lower, so that the client gets an ordinary error first. [Codex study](results/codex-responses-2026-12-21.md#3-empirical-l2-process-ceiling-study-under-runsc)
11. **Lost monitoring has to stop the work.** Without the sensor the container does not start, and if the sensor dies later, no further call leaves the box. [Live round](results/live-round-2026-12-18.md#failure-handling)
12. **"Look, then take" fails as soon as two do it at once.** Of ten sessions started together, three ran, because all had looked for a free network range first. Now Docker's refusal decides. [Study, row 10](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
13. **Clean up what you own, not what has your name.** Our tools could have deleted a VM that somebody else had started under the same name. [Study, row 15](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)

## Gateway

14. **Rebuild every request from a list of known fields.** Accepting a field and passing it on are two decisions. Claude Code sends an ID of its installation with each request: we accept the field and drop it. [Study, row 4](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
15. **Scan the text that the model will read.** The same gap came back four times: a secret split over the parts of a message, over other fields, over new block types, and over two messages. Join the text the way the model service does, then look. [Design study](results/claude-code-design-2026-12-22.md#8-what-the-nine-adapters-teach)
16. **A refusal needs a record too.** Half a character ended a request safely, but left nothing to investigate. [Study, row 20](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
17. **Change requests at random.** Tests written by hand try what their author thought of. 1,500 changed requests for each API take 0.2 s together. [Study](results/claude-code-study-2026-12-22.md#10-lessons-for-the-next-client)
18. **A protocol is a table entry, not a question.** "Is it Responses?" stood in several places, and the third protocol fitted nowhere. [Study, row 2](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
19. **The three APIs count tokens differently.** Messages leaves cached tokens out of the prompt, the other two include them. Mixing this up counts them twice or not at all. [Design study](results/claude-code-design-2026-12-22.md)

## A new client

20. **Record it before you build for it.** Documentation describes what a client can send. A recording against a scripted service shows what it does send — including undocumented quirks such as Antigravity `1.6.2` placing `functionResponse` under `role: "model"` and fixing `maxOutputTokens: 65536` — and becomes the test for its next version. [Claude Code](results/claude-code-study-2026-12-22.md#10-lessons-for-the-next-client) · [Antigravity](results/antigravity-study-2026-12-22.md#4-empirical-wire-discovery-and-hostile-workspace-proof)
21. **Check the request, not the setting.** Cline accepted an output limit and ignored it. Hermes ignored the address of the model service. [Cline](results/cline-design-2026-12-19.md) · [Hermes](results/harness-compare-2026-12-18.md#findings-while-setting-up-hermes)
22. **Quiet the client first, open the gateway second.** A switch in the client is easier to review than a new field in the gateway.
23. **The workspace is input to the client, too.** A settings file in a repository can start commands or send all requests elsewhere. Test every client with a repository that tries. [Study, row 8](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
24. **Measure the need instead of believing it.** "4 GB or more" was a requirement for a computer. Claude Code used 54 to 69 MiB. [Study](results/claude-code-study-2026-12-22.md#4-what-claude-code-needs)
25. **Break it before you call it done:** a secret, a dead sensor, a cut reply, a hostile repository, too little memory, and two sessions at once.

## Benchmark

26. **Know what is in the prompt cache.** Empty it before every task, or once per client and report cached tokens apart (LB2). A warm start cut the time to the first token from 149 to 19.5 ms. Swapping the model empties it. [Live round](results/live-round-2026-12-18.md#calibration-reproduces-and-the-prompt-cache-warms-up) · [Setup](results/lb-setup-2026-12-19.md)
27. **Set the sampling yourself, all of it.** Pi sent no temperature, so the server's default of 1.0 applied until we read the recorded calls. With six models, the server's default for one was not the recommended value, and its configuration cut the replies of another at a quarter of what we ask for, without a word. [Live round](results/live-round-2026-12-18.md#what-a-call-costs-and-where-the-time-goes) · [ADR-0013](adr/0013-sampling-per-model.md)
28. **Separate the model's time from the client's.** Hermes took twice as long as Pi. The model's share differed by about a second. The client itself needed 6 s instead of 1 s. [Comparison](results/harness-compare-2026-12-18.md#results)
29. **Change a limit for everyone or for no one, and look for the one behind it.** Codex needed more processes. The new limit applies to all clients, and older results are no longer comparable. When Pi was allowed to fill its window with one reply, four other limits would have ended the task instead: the size of a reply, the time and the tokens of a task, and the time for the verifier. [ADR-0015](adr/0015-whole-window-for-pi.md)
30. **Ask of every retry what it could hide.** Runs that the kernel had killed counted as platform errors, and the tool repeated them until one passed. [Study, row 12](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
31. **When everybody passes, the tasks only measure cost.** All 945 measured runs before LB2 passed their tests. Harder tasks helped, but ten are still too few: [LB2](results/lb2-study-2026-12-24.md#3-skill) solved 24 to 30 of 30, and chance can explain that.
32. **A rule that matches text raises false alarms.** `AS-050` cannot tell a command from a text that looks like one. It held 25 of 720 and 12 of 180 results, and the 12 cannot be explained for certain, because only the name of the rule was stored. [Study](results/claude-code-study-2026-12-22.md#63-the-12-results-on-hold)
33. **Try a decision rule on equal clients before you trust it.** Ours finds a "clear" difference in 65 % of cases where there is none, because it looks at 66 pairs. Run `tools/bench_chance.py` on the pilot before the tag. [LB2](results/lb2-study-2026-12-24.md#3-skill)
34. **Keep what the agent wrote.** The code was deleted with the VMs, so nobody can say why a hard task failed. A series now keeps it ([ADR-0014](adr/0014-keep-what-the-agent-wrote.md)). [LB2](results/lb2-study-2026-12-24.md#what-we-got-wrong)
35. **A client is fast if it makes the model write less.** The model's time follows its output tokens almost exactly, and the client's own time is under 10 %. [LB2](results/lb2-study-2026-12-24.md#4-time-turns-and-tokens)
36. **Size a container for the client and the project's tests together.** In 10 of 11 runs that ran out of memory, the repair was already right. [LB2](results/lb2-study-2026-12-24.md#5-memory-threads-and-processor)

## Working together

37. **Run the real thing early.** About 19,500 lines of offline simulators ended in an archive. The findings that shaped the design came from real VMs. If something can run in the VM, do not simulate it.
38. **The author does not approve.** A model from another family found four errors that 704 tests and two live rounds had not shown. [Study](results/claude-code-study-2026-12-22.md#84-working-with-an-ai-developer)
39. **Several reviewers can share one wrong assumption.** An [outside audit](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/audit/EXTERNAL-AUDIT-CARBON.md) showed this for our own reviews. Follow one real task from the command line to the score, and check what each part received.
40. **Know what a review covered.** Astra confirmed that the code does what it says. It could not search for ways around it, and said so. A good review is no security approval.
41. **Review the measuring tools like the product.** All four of those errors were in tools that measure or publish. Such errors fail no test. They change what you believe.
42. **Reproduce a finding, then look for its relatives.** After the first review the same mistake turned up in places that it had not named. One finding could not be reproduced at all, and the attempt showed another error right beside it. [Project review](results/project-review-2026-12-22.md#9-what-the-second-review-changed)
43. **An open item in a shared part belongs to the next one who builds on it.** The secret split over two messages was known, written down, and passed on. [Study, row 19](results/claude-code-study-2026-12-22.md#81-what-was-difficult-and-what-solved-it)
44. **Two agents and two rounds are enough.** One builds, one from another family reviews. What they cannot settle, Tatu decides.
45. **Restructure and add in separate commits.** Then the first one can prove that nothing changed.
46. **A rule that is not loaded does not exist.** `CLAUDE.md` asked in words to read `AGENTS.md`, and the skills lay where Claude Code does not look. Check what a new session of the installed version really gets, because its documentation can be behind. In Claude Code, `/context` lists it. [Project review](results/project-review-2026-12-22.md#4-what-agents-get-to-see)
47. **Write down decisions and results, not the way to them.** A session forgets. What the repository holds is all that the next one knows.
48. **A check has to refuse what it cannot read.** Our test of the roadmap skipped a row with a bold ID, so a sixth active row passed. Break a new guard with input that it does not expect, and with none at all: an empty folder, an emptied list, a rule inside a comment. All three once passed. [Project review](results/project-review-2026-12-22.md#9-what-the-second-review-changed)
49. **Unused code can carry the only test of code that is in use.** Rehearse a deletion in a copy and run `python3 -B -m tools.covered` there. When we did, all remaining tests passed, and six lines of live code had lost their last one. [Project review](results/project-review-2026-12-22.md#the-scope-of-p25)
50. **Provoke a race with a pause, not with load.** A pause of 50 ms at the right place showed every time what load showed once in 350 runs. Our load test opened so many connections that the workstation accepted no new ones for about a minute. [Project review](results/project-review-2026-12-22.md#9-what-the-second-review-changed)
51. **Leave out one repair at a time.** Our recorder for partial scores counted a check as passed although parts of it had failed. Only a solution that lacked exactly one repair showed it. [test_hard_tasks](../tests/test_hard_tasks.py)
52. **Let a test prepare its input with the product's own code.** Ours laid out the workspace by itself, with `TASK.md` in it. It passed, and the first run in a VM showed that file as deleted by the client. [test_bench_series](../tests/test_bench_series.py)
53. **Run a test suite in every mode it has.** A new test of ours went in between another test and its `skipUnless`, and took the condition over. It was then skipped on every normal computer, and the test for the sensor ran where there is no sensor. All our runs had the sensor, so only the review saw it. [test_e2e_docker](../tests/test_e2e_docker.py)
54. **Pilot every combination on the computer as it will be in the series.** The scripted rehearsal and the model check had passed for all seven models. With the VM and a browser running, the service refused the largest one for lack of main memory, and our series would have stopped there in the first ten minutes. [Study plan](results/lb3-study-plan-2026-12-27.md#10-what-can-go-wrong)
