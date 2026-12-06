/* Pure record selection: never invent a checkpoint or combine different steps. */
const RunEvidence = {
  checkpoint(run, outcome) {
    const metric = run.metrics.at(-1);
    const step = metric.step;
    const saved = run.config.save_every > 0 && (step === run.config.num_steps || step % run.config.save_every === 0);
    return {
      step,
      metric,
      initial_buffer_size: run.initial_buffer_size,
      saved_task_count: run.tasks.filter((task) => task.step <= step).length,
      adapter_path: saved ? `${run.config.output_dir}/checkpoint-${step}` : null,
      evaluation: outcome?.step === step ? outcome : null,
    };
  },
  record(run, metric, task, stage, templates, outcome) {
    const base = { run: run.id, model: run.model, stage, sources: run.sources };
    if (stage === -1) return { ...base, recorded: false, implementation_only: true, source: 'darwin/prompts.py', code: templates.predator_implementation };
    if (stage === 4) return { ...base, config: run.config, ...this.checkpoint(run, outcome) };
    return {
      ...base,
      metric,
      selected_task: stage <= 2 && task?.step === metric.step ? task : null,
      config: stage === 3 ? run.config : undefined,
      prompt_template: stage === 0 ? templates.build_proposer_messages : stage === 2 ? templates.build_solver_messages : undefined,
    };
  },
};
