(() => {
  'use strict';
  const methods = [
    ['active-recall', '主动回忆', '先回忆再核对', '围绕主题设计主动回忆问题，先提问后给答案，并指出易混点。'],
    ['spaced-repetition', '间隔重复', '按记忆间隔安排复习', '将主题拆成适合间隔重复的要点，安排递进复习节点和提取问题。'],
    ['feynman', '费曼法', '用简单语言解释概念', '用通俗语言分层解释主题，标出理解断点并用例子检验。'],
    ['cornell', '康奈尔笔记', '线索、笔记与总结', '按康奈尔笔记组织内容：线索问题、详细笔记、简洁总结。'],
    ['error-analysis', '错题归因', '分析错误原因并纠正', '围绕主题列出典型误区，分析错误原因、正确思路和迁移练习。'],
    ['memory-palace', '记忆宫殿', '把要点放进空间位置', '设计一条空间路线，把主题要点依次安放在熟悉场景的位置上，并给出回忆路径。'],
    ['acronym', '口诀首字母', '压缩成好记的口诀', '把主题要点压缩成朗朗上口的口诀或首字母缩写，并逐条还原含义。'],
    ['story-chain', '故事串联', '用情节串起零散要点', '把互不相关的要点编成有因果或画面感的故事链，按情节顺序复述。'],
    ['dual-coding', '图像双编码', '文字配画面一起记', '为每个要点设计可想象的画面或结构图，文字与图像一一对应。'],
    ['elaborative-interrogation', '精细提问', '追问为什么和怎么办', '围绕主题连续追问“为什么”“如果…会怎样”，用解释性问答加深理解。'],
    ['interleaving', '交错练习', '混合题型交替复习', '把主题拆成多类问题交错排列，避免同类题连续出现，并标注切换理由。']
  ].map(([id, name, desc, systemPrompt]) => ({ id, name, desc, systemPrompt }));
  const styles = [
    ['knowledge-card', '知识卡片', '重点卡片化', '使用标题、分区和重点卡片呈现知识。'],
    ['comparison-table', '对比表', '并列比较异同', '优先用语义清晰、可窄屏浏览的对比表呈现差异。'],
    ['timeline', '时间线', '按先后顺序组织', '用有序步骤或时间线组织内容，突出阶段和因果。'],
    ['qa-flashcards', '问答闪卡', '问题与答案成对', '将内容拆成简短问答闪卡，便于遮挡答案自测。'],
    ['minimal-outline', '极简大纲', '层级大纲提炼', '用精简的标题与列表呈现层级大纲，避免冗长段落。']
  ].map(([id, name, desc, systemPrompt]) => ({ id, name, desc, systemPrompt }));
  function composePrompt(promptId, templateId, instruction) {
    const method = methods.find((item) => item.id === promptId);
    const style = styles.find((item) => item.id === templateId);
    if (!method || !style) throw new Error('请选择有效的记忆方法和呈现样式');
    return { prompt_id: method.id, template_id: style.id, systemPrompt: method.systemPrompt + '\n' + style.systemPrompt + '\n只返回 JSON 对象，包含 html 字符串及可选 suggestion 字符串；不要在 JSON 外输出内容。', instruction: String(instruction || '') };
  }
  window.WB_PROMPTS = Object.freeze({ methods: Object.freeze(methods), styles: Object.freeze(styles), composePrompt });
})();
