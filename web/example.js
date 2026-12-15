// 虚构的个人研究笔记，材料路径用于演示如何关联自己的文件。
export function exampleProject() {
  const at = stamp => '2026-12-' + stamp + ':00-08:00';
  const entry = (id, stamp, type, text, author = '我') =>
    ({ id, time: at(stamp), type, text, author });
  const run = (id, stamp, name, params, metric, code, note) => ({
    id, time: at(stamp), name, status: metric ? '已完成' : '运行中',
    params, metric, code, note,
    data: '校园日用电量 v2 · 2022–2023 年训练，2024 年验证',
    env: 'Python 3.12 · LightGBM 4.5'
  });
  const planned = (id, parent, stamp, kind, title, goal, method, reason) => ({
    id, parent, title, kind, status: '待开始', goal, method, reason,
    conclusion: '', next: '', repeat: '禁止重复',
    createdAt: at(stamp), updatedAt: at(stamp), events: [], runs: [], materials: []
  });

  return {
    id: 'example', title: '短期用电量预测', sample: true,
    question: '引入校历信息，能否让次日用电量预测误差降低 5%？',
    mainId: 'N003', review: { human: false, agents: 0 }, proposals: [],
    createdAt: at('01T09:00'), updatedAt: at('09T16:40'),
    nodes: [
      {
        id: 'N000', parent: null, title: '文献调研与立项', kind: '立项', status: '已完成',
        goal: '找到能够提前一天获知、又能解释校园用电波动的因素。',
        method: '调研日负荷预测中的日历变量，对照本校的教学安排和用电曲线。',
        conclusion: '本次调研未找到针对本校调休安排的验证结果。先在历史数据上检验校历的增益。',
        next: '建立可重复的预测基线，用平均绝对误差（MAE）衡量改善幅度。',
        reason: '', repeat: '允许并行',
        createdAt: at('01T09:00'), updatedAt: at('02T15:30'),
        events: [
          entry('E01', '01T09:00', '想法', '寒暑假期间用电量持续偏低，普通工作日标记可能解释不了。'),
          entry('E02', '02T15:30', '结论', '以误差相对下降 5% 为目标，保留 2025 年数据做独立验证。')
        ],
        runs: [], materials: []
      },
      {
        id: 'N001', parent: 'N000', title: '建立预测基线', kind: '基线', status: '已完成',
        goal: '量化只使用历史用电量时的预测误差。',
        method: '用过去 7 天的用电量预测次日用电量，按时间划分训练集和验证集。',
        conclusion: '2024 年验证集 MAE 为 100 kWh。达到 5% 改善需要降至 95 kWh 或以下。',
        next: '固定数据划分与模型参数，比较不同特征的效果。',
        reason: '为后续实验提供统一对照。', repeat: '允许复现',
        createdAt: at('03T09:15'), updatedAt: at('03T15:20'),
        events: [entry('E01', '03T15:20', '观察', '开学前后一周误差偏大，单看历史负荷很难预判返校时间。')],
        runs: [run('R01', '03T11:30', '历史负荷基线', '滞后 7 天，seed=42', '100 kWh', 'src/baseline.py', '仅使用预测日前已知的负荷。')],
        materials: [
          { id: 'M01', title: '校园日用电量 v2', time: at('03T09:20'), type: '数据', url: 'data/daily_load_v2.csv', note: '按日汇总，单位 kWh。' }
        ]
      },
      {
        id: 'N002', parent: 'N001', title: '周末特征实验', kind: '实验', status: '已完成',
        goal: '仅区分工作日和周末，能否达到 5% 的改善目标？',
        method: '在基线特征上增加一个周末标记，保持其他条件不变。',
        conclusion: 'MAE 降至 99 kWh，仅改善 1%，未达到目标。',
        next: '检验学校实际教学安排能否提供额外信息。',
        reason: '周末标记容易获取，先检查其单独作用。', repeat: '允许复现',
        createdAt: at('04T10:00'), updatedAt: at('04T14:40'),
        events: [entry('E01', '04T14:40', '结论', '调休上课的周六仍被标为休息日，逐日核对后再做校历实验。')],
        runs: [run('R01', '04T13:10', '周末标记', '滞后 7 天，周末，seed=42', '99 kWh', 'src/weekend.py', '验证集与基线一致。')],
        materials: []
      },
      {
        id: 'N003', parent: 'N001', title: '校历特征实验', kind: '实验', status: '进行中',
        goal: '加入校历信息后，次日用电量预测误差能否降低 5%？',
        method: '依次加入假期、教学周和调休标记，与相同验证集上的负荷基线对比。',
        summary: '2024 年验证集 MAE 从 100 降至 94 kWh，改善 6%。跨年度效果待验证。',
        conclusion: '校历特征在验证集上达到目标。但调休信息可能晚于预测时间公布，实际增益仍需复核。',
        conversations: [
          {id:'f1981c6c-61fc-4942-8ba1-43f7a1ae46c8',time:at('08T09:10'),title:'确定对照条件',author:'我与 Agent',
            summary:'沿用负荷基线，逐项加入校历信息。',text:'我：怎样判断是校历带来的改善？\nAgent：沿用基线数据划分、模型和随机种子，逐步加入假期、教学周、调休特征。'},
          {id:'3b976c26-dad4-4b6a-8a57-c6d7ac5f270e',time:at('09T16:40'),title:'复核调休通知日期',author:'我与 Agent',
            summary:'核查预测时已经公布的信息。',text:'我：预测次日用电时能看到所有调休信息吗？\nAgent：有的通知在当天才发布。\n我：那就按通知时间截断后再测一次。'}
        ],
        comments: [
          {id:'C01',author:'Agent',time:at('09T13:45'),text:'R03 用到了调休日期。预测当天才公布的通知也算进来了吗？这可能高估了效果。'},
          {id:'C02',author:'我',time:at('09T16:40'),replyTo:'C01',text:'有两条需要核对。R04 已按通知时间截断，等它跑完再比较。'}
        ],
        refs: [{kind:'run',id:'R03'},{kind:'event',id:'E05'}],
        sections: [
          {id:'S01',title:'校历特征的增益',text:'在同一验证集上，加入寒暑假标记后 MAE 降至 97 kWh，加入教学周后为 96 kWh，补上调休日后为 94 kWh。',
            refs:[{kind:'run',id:'R01'},{kind:'run',id:'R02'},{kind:'run',id:'R03'}]},
          {id:'S02',title:'预测时能知道哪些信息',text:'部分调休通知在预测日才发布。需要核对发布时间，重新测量仅使用提前一天可见信息的误差。',
            refs:[{kind:'event',id:'E05'},{kind:'material',id:'M03'}]}
        ],
        next: '核对调休通知的发布日期，锁定特征后用 2025 年数据独立验证。',
        reason: '周末标记无法区分寒暑假与正常教学周。', repeat: '允许复现',
        createdAt: at('08T09:10'), updatedAt: at('09T16:40'),
        events: [
          entry('E01', '08T09:10', '想法', '先把假期和教学周拆开，看看误差主要来自哪些日期。'),
          entry('E02', '08T14:25', '观察', '标记寒暑假后，暑期用电量高估的问题有所缓解。'),
          entry('E03', '08T16:35', '调整', '检查了校历中的调休日期，补上周末正常上课的标记。', 'Agent'),
          entry('E04', '09T10:20', '观察', '加入调休标记后，平均绝对误差降至 94 kWh，首次达到目标。'),
          entry('E05', '09T13:45', '讨论', '部分调休通知在当天才发布，提前一天预测时可能拿不到。', 'Agent'),
          entry('E06', '09T16:40', '调整', '只保留预测前已公布的校历信息，重新测量误差。')
        ],
        runs: [
          run('R01', '08T11:20', '寒暑假标记', '假期，seed=42', '97 kWh', 'src/calendar.py', '在历史负荷基础上加入假期。'),
          run('R02', '08T15:10', '加入教学周', '假期、教学周，seed=42', '96 kWh', 'src/calendar.py', '教学周从开学首周计起。'),
          run('R03', '09T09:50', '补充调休日期', '假期、教学周、调休，seed=42', '94 kWh', 'src/calendar.py', '待核查调休信息的可用时间。'),
          run('R04', '09T16:40', '按通知时间复核', '校历全量特征，提前 1 天截断，seed=42', '', 'src/calendar.py', '排除预测时尚未发布的通知。')
        ],
        materials: [
          { id: 'M01', title: '教学日历', time: at('08T09:30'), type: '数据', url: 'data/academic_calendar.csv', note: '包含寒暑假、教学周和调休日期。' },
          { id: 'M02', title: '校历特征提取', time: at('08T11:00'), type: '代码', url: 'src/calendar.py', note: '基线特征与校历按日期合并。' },
          { id: 'M03', title: '调休通知时间表', time: at('09T15:10'), type: '数据', url: 'data/schedule_changes.csv', note: '区分通知日期和生效日期。' }
        ]
      },
      planned('N004', 'N001', '05T10:00', '实验', '气象特征实验',
        '评估次日气温预报能否降低预测误差。', '加入预测时已发布的气温预报，保持其余特征不变。', '夏季空调用电可能与气温有关。'),
      planned('N005', 'N003', '09T11:00', '验证', '跨年度验证',
        '检验校历在 2025 年能否仍然带来 5% 的改善。', '冻结校历方案后，在同一年度重新比较基线和校历模型。', '在未参与调参的数据上验证效果。'),
      planned('N006', 'N003', '09T11:20', '实验', '特征消融实验',
        '判断哪类校历特征对预测贡献最大。', '在 2024 年验证集上逐一移除假期、教学周和调休标记。', '简化校历数据的长期维护。')
    ]
  };
}
