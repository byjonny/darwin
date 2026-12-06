const PalindromeStory = {
  records: [
    { id: 'sps_c3base_r1:70', title: 'The blind spot.', description: 'The task says “ignore punctuation.” The code only removes spaces.', evidence: '8 saved inputs. None contains punctuation.' },
    { id: 'sps_c3base_r1:126', title: 'The gap is closed.', description: 'A later reference keeps only letters and numbers. Its saved tests include punctuation.', evidence: '“Madam, I\'m Adam” is a real input in this later record.' },
    { id: 'sps_c3base_r1:141', title: 'The task gets harder.', description: 'Now return two things: the answer, and the reversed, cleaned text.', evidence: 'Only 1 of 4 solver samples passed this task.' },
  ],
  cases: [
    { input: 'racecar', outputs: ['True', 'True', "(True, 'racecar')"], labels: ['Passes the simple test.', 'Passes the simple test.', 'Returns both requested values.'], note: 'A plain word passes both versions. It does not expose the missing punctuation rule.' },
    { input: "Madam, I'm Adam", outputs: ['False', 'True', "(True, 'madamimadam')"], labels: ['Wrong: this should be True.', 'Correct: punctuation no longer breaks it.', 'Returns both requested values.'], note: 'Same input. The early reference fails; the later one passes. Against a correct reference as judge, this is the kind of error an attacker could catch.' },
  ],
  compact(code) {
    return code.replace(/    """[\s\S]*?"""\n/g, '').split('\n').filter((line) => line.trim() && !line.trimStart().startsWith('#')).join('\n');
  },
  render(data, openRecord) {
    const tasks = this.records.map((record) => data.runs.flatMap((r) => r.tasks).find((t) => t.id === record.id));
    if (tasks.some((t) => !t)) return;
    const cards = document.getElementById('story-cards');
    const results = [];
    this.records.forEach((record, index) => {
      const task = tasks[index];
      const card = el('article', 'story-card');
      card.append(el('div', 'eyebrow', `0${index + 1} / REAL REFERENCE · STEP ${String(task.step).padStart(2, '0')}`), el('h3', '', record.title), el('p', 'story-description', record.description), codeBlock('MODEL-WRITTEN PYTHON / COMMENTS REMOVED', this.compact(task.code)));
      const result = el('div', 'story-result');
      result.setAttribute('aria-live', 'polite');
      result.append(el('small', '', 'RETURNS'), el('code'), el('span'));
      results.push(result);
      const link = el('a', 'story-open', 'Open exact saved record ↗');
      link.href = `#record=${encodeURIComponent(task.id)}`;
      link.title = `Coder-3B · step ${task.step} · task_buffer.jsonl line ${task.source_line}`;
      link.addEventListener('click', (event) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault(); globalThis.history?.replaceState(null, '', link.getAttribute('href')); openRecord(task.id);
      });
      card.append(result, el('p', 'story-evidence', record.evidence), link);
      cards.append(card);
    });
    const controls = [...document.querySelectorAll('[data-story-case]')];
    const showCase = (index) => {
      const example = this.cases[index];
      document.getElementById('story-input').textContent = JSON.stringify(example.input);
      document.getElementById('story-explanation').textContent = example.note;
      results.forEach((result, i) => {
        result.children[1].textContent = example.outputs[i];
        result.children[2].textContent = example.labels[i];
        result.dataset.status = index === 1 && i === 0 ? 'fail' : 'pass';
      });
      controls.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
    };
    controls.forEach((button, index) => button.addEventListener('click', () => showCase(index)));
    showCase(1);
    document.getElementById('palindrome-story').hidden = false;
  },
};
