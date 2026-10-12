const { Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType } = require('docx');
const fs = require('fs');

// ===== 访谈记录 .docx =====
const interview = new Document({
  styles: {
    default: { document: { run: { font: "Microsoft YaHei", size: 22 } } },
  },
  sections: [{
    children: [
      new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun("内控专项检查访谈记录")] }),
      new Paragraph({ children: [new TextRun("被检查单位：星海跨境贸易（深圳）有限公司")] }),
      new Paragraph({ children: [new TextRun("访谈日期：2026-07-10")] }),
      new Paragraph({ children: [new TextRun("访谈对象：陈建国（总经理）、李芳（财务负责人）、王强（采购经理）")] }),
      new Paragraph({ children: [new TextRun("")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("一、控制环境")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：公司是否有书面的内控制度或员工手册？")] }),
      new Paragraph({ children: [new TextRun("答：没有正式的内控手册。有一些零散的口头规定，比如大额付款要告诉我一声，但没有写下来。各部门基本按习惯做事。")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：关键岗位的职责是否有明确分离？比如采购和付款是否同一个人负责？")] }),
      new Paragraph({ children: [new TextRun("答：财务部只有李芳一个人，她既管记账也管出纳。采购这边，王强从选供应商到下单都是他负责。我们小公司，人不多，没有严格分那么细。")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("二、风险评估")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：公司有没有定期评估经营风险？比如关税变化、平台规则变化这些？")] }),
      new Paragraph({ children: [new TextRun("答：没有正式的流程。我们看到新闻或者同行出事才关注。比如去年同行被Temu罚款了，我们才去看了下规则。但没有定期做的习惯。")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("三、控制活动")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：采购下单前有没有独立的审批流程？")] }),
      new Paragraph({ children: [new TextRun("答：王强自己看库存决定采购量，然后微信和我说一声就下单了。没有系统审批，也没有第二人复核采购价格和数量。")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：退款退货有独立的审核吗？还是销售人员可以直接退？")] }),
      new Paragraph({ children: [new TextRun("答：客服收到退货申请后自己判断能不能退。金额小的就直接退了。没有财务或者第二人复核这个环节。")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：跨境收付款有没有做外汇合规核对？比如汇率损失、申报这些？")] }),
      new Paragraph({ children: [new TextRun("答：这个没有专门做。我们收了美金直接结汇，没核对过汇率是否合理，也没有人复核。")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：上架商品前会不会做知识产权筛查？比如查一下有没有侵权风险？")] }),
      new Paragraph({ children: [new TextRun("答：没有系统做这个。运营看到什么好卖就上什么，碰到投诉再下架。之前被投诉过两次，扣了一些钱，但没引起重视。")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("四、信息与沟通")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：公司的财务数据能不能追溯到原始业务单据？")] }),
      new Paragraph({ children: [new TextRun("答：财务做账基本靠Excel，没有和平台数据打通。月底李芳根据平台后台截图和银行流水手工记账。如果数据对不上，就按银行的为准。")] }),

      new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("五、监督")] }),
      new Paragraph({ children: [new TextRun("")] }),
      new Paragraph({ children: [new TextRun("问：公司有没有内部审计或定期自查的机制？")] }),
      new Paragraph({ children: [new TextRun("答：没有。我们这么小的公司哪需要审计。不过年底会让外面的代账公司帮忙看看账。")] }),
    ]
  }]
});

Packer.toBuffer(interview).then(buf => {
  fs.writeFileSync("interview_record.docx", buf);
  console.log("Created interview_record.docx");
});

// ===== 现有制度文件 .txt =====
const policyText = `
星海跨境贸易（深圳）有限公司
内部管理规定（2025年3月版 试行）

一、采购管理
1. 采购申请由部门负责人审批。
2. 单笔金额超过5万元的采购，需邮件报总经理知悉。
3. 供应商由采购经理自主选择，无需跨部门评审。
4. 采购合同由总经理签字后生效。

二、财务管理
1. 日常付款由财务人员编制付款凭证，经总经理审批后支付。
2. 每月编制银行余额调节表。
3. 发票管理：收到发票后由财务登记入账。

三、销售管理
1. 商品定价由运营部门根据市场价格自主决定。
2. 促销活动由运营负责人审批。
3. 退货退款由客服人员自行判断处理。

四、人事管理
1. 招聘由各部门自行负责，人事协助办理入职手续。
2. 薪资由财务计算，总经理审批后发放。

五、附则
1. 本规定自2025年4月1日起试行。
2. 如有未尽事宜，由总经理决定处理方式。
`.trim();

fs.writeFileSync("existing_policy.txt", policyText, "utf-8");
console.log("Created existing_policy.txt");

// ===== 组织架构说明 .txt =====
const orgText = `
星海跨境贸易（深圳）有限公司 组织架构

总经理（陈建国）
├── 采购部（王强，3人）
│   └── 负责供应商开发、采购下单、库存管理
├── 运营部（张伟，8人）
│   ├── Temu运营组（上架、定价、促销、客服）
│   └── Amazon运营组
├── 财务部（李芳，1人）
│   └── 负责全部财务工作：记账、出纳、报税、薪资
└── 仓储部（刘洋，4人）
    └── 负责收货、发货、库存盘点（旺季增加临时工）

说明：
- 财务部仅1人，同时担任会计和出纳，无独立复核。
- 采购经理独立负责从选品到下单全流程，无价格复核。
- 公司无独立的内审或合规岗位。
- 公司无IT部门，财务使用Excel手工记账，未与电商平台系统对接。
`.trim();

fs.writeFileSync("org_structure.txt", orgText, "utf-8");
console.log("Created org_structure.txt");
console.log("All test files created.");
