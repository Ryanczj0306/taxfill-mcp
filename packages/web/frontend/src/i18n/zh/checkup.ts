import type { checkup as english } from "../en/checkup";

// 计算结果里的说明。参数见 docs/dev/WEB_CONTRACT.md 的 "Text"。
export const checkup: Record<keyof typeof english, string> = {
  // Words put into the sentences below
  "person.taxpayer": "你",
  "person.spouse": "你的配偶",
  "person.unnamed": "受抚养人名单上的第 {n} 位",
  "residency.resident": "税务居民",
  "residency.nonresident": "非税务居民",
  "residency.dual_status": "双重身份（Dual-status），一段时间是税务居民，一段时间不是",
  "residency.unknown": "还没有确定",
  "treaty_income.dividends": "股息",
  "treaty_income.interest": "利息",
  "treaty_income.royalties_industrial": "专利和商标的版税",
  "treaty_income.royalties_film_tv": "电影和电视的版税",
  "treaty_income.royalties_copyright": "版权的版税",
  "treaty_income.capital_gains": "卖出投资的收益",
  "oi_item.b": "B 项，你在哪个国家申报为税务居民",
  "oi_item.c": "C 项，有没有申请过绿卡",
  "oi_item.d1": "D1 项，有没有当过美国公民",
  "oi_item.d2": "D2 项，有没有拿过绿卡",
  "oi_item.e": "E 项，12 月 31 日那天的签证类型",
  "oi_item.f": "F 项，有没有换过签证或移民身份",
  "oi_item.g": "G 项，出入美国的日期",
  "oi_item.h": "H 项，最近三年在美国的天数",
  "oi_item.i": "I 项，以前有没有报过美国的税",
  "oi_item.j": "J 项，是不是为信托报税",
  "oi_item.k": "K 项，有没有用另一种方法判断工资的来源",
  "oi_item.months_claimed": "L1(c) 项，以前的年度按协定申请过多少个月",
  "oi_item.l2": "L2 项，这笔收入有没有在别的国家交税",
  "oi_item.l3": "L3 项，是不是依据主管当局（Competent Authority）的决定",
  "oi_item.other": "这张表上的另一项",

  // Why there is no figure: something is open
  "problem.other": "这里有个地方需要再看一下。代码：{code}",
  "problem.question_open": "“{question}”还没有回答。",
  "problem.question_unknown":
    "“{question}”的回答是“我不知道”。这里需要一个答案才能算出数字。查清楚以后可以回来填。",
  "problem.answer_not_readable": "“{question}”保存的回答读不出来，请重新回答。",
  "problem.answer_not_covered":
    "“{question}”的回答涉及 TaxFill 不计算的规则。如果情况确实如此，可以请专业报税人士来计算。",
  "problem.facts_contradict": "这里有几处互相对不上：{places}。请再看一遍，改掉有错的那一处。",
  "problem.possible_duplicate_document":
    "这些文件看起来像是同一份，或者把同一笔钱写了两次：{documents}。请说明它们是不是不同的文件。",
  "problem.same_document_entered_twice": "你说过这些是同一份文件：{documents}。请删除其中一份，以免重复计算。",
  "problem.document_missing":
    "好像少了一份文件：{owner}的 {document_kind} 表。你的回答或其他文件里提到了它。请补上，或者修改回答。",
  "problem.document_not_entered": "你说过{owner}有 {document_kind} 表，但上面的数字还没有输入。请把它们填进来。",
  "problem.document_box_missing":
    "{document_id}的第 {box} 格在这里是空的。请看原件并填上。如果原件上也是空的，就填 0。",
  "problem.document_box_missing.1099-B.1b":
    "{document_id}的第 1b 格在这里是空的。如果原件上也是空的，请按你自己的记录填买入的日期；分几天买入的，填 VARIOUS。",
  "problem.document_box_missing.1099-B.1e": "{document_id}的第 1e 格在这里是空的。如果原件上也是空的，说明券商不知道成本，请按你自己的记录填当初花的钱。不知道成本时不要填 0，否则卖出的全部金额都会算成收益。如果股票是雇主给的，请再看一遍关于股票来源的回答，那时成本要用别的方法算。",
  "problem.document_box_missing.1099-B.2_long_term":
    "{document_id}的第 2 格，短期和长期在这里都没有勾选。如果原件上也没有勾选，持有超过一年就勾选长期，否则勾选短期。",
  "problem.document_box_missing.1099-B.12":
    "{document_id}的第 12 格在这里没有勾选。原件上勾选了，就在这里也勾选。原件上没有勾选，说明券商没有把成本报给 IRS，请填 Form 8949 的字母：持有不超过一年填 B，超过一年填 E。",
  "problem.document_box_missing.1042-S.10":
    "{document_id}的第 10 格在这里是空的。这是算作你已经交了的税，请照原件填写。如果原件上也是空的，就用第 7a 格加第 8 格，再减去第 9 格。",
  "problem.document_box_missing.W-2.15_state":
    "{document_id}的第 15 格在这里是空的。“Other”那一格里的缩写（比如 DI 或 PFML）代表什么，要看是哪个州。请照原件填写。如果原件上也是空的，就填你工作的那个州。",
  "problem.document_box_missing.W-2.20":
    "{document_id}的第 20 格在这里是空的。在加州，第 19 格可能是州残疾保险（SDI），算州税；也可能是雇主自己的保险计划（VPDI），不算。请填原件上印的名称。如果原件上没有，请看工资单上写的是哪一种。",
  "problem.box_not_readable": "{document_id}第 {box} 格填的内容用不了。请对照原件重新填写。",
  "problem.box_not_readable.1099-B.applicable_8949_checkbox":
    "{document_id}上填的 Form 8949 字母用不了。它应该是 A、B、D 或 E；券商不知道你持有了多久时是 X。请对照原件重新填写。",
  "problem.document_box_missing.named": "{document_id}的“{box}”在这里是空的。请看原件并填上。",
  "problem.document_box_missing.current":
    "{document_id}的“{box}”在这里是空的。请看原件并填上。如果这一期没有这笔钱，就填 0。",
  "problem.document_box_missing.ytd":
    "{document_id}的“{box}”在这里是空的。请看原件并填上。如果今年没有这笔钱，就填 0。如果原件上没有全年累计，请把今年所有工资单上的数字加起来。",
  "problem.box_not_readable.named": "{document_id}的“{box}”填的内容用不了。请对照原件重新填写。",

  // Why there is no figure: TaxFill does not cover it
  "problem.document_kind_not_covered": "TaxFill 可以保存 {document_kind} 表，但目前还不能用它来计算报税表。",
  "problem.document_kind_not_covered.split_year":
    "你这一年分成两段：一段是非税务居民，一段是税务居民。对这样的年度，TaxFill 目前还不能用 {document_kind} 表来计算报税表。可以请专业报税人士帮忙。",
  "problem.box_not_covered":
    "{document_id}第 {box} 格有金额，而 TaxFill 不计算这一项。请核对原件上是不是也写在这一格。",
  "problem.box_not_covered.named":
    "{document_id}的“{box}”有金额，而 TaxFill 不计算这一项。请核对原件上是不是也写在这个位置。",
  "problem.document_owner_not_covered":
    "{document_id}属于{owner}。这份报税表只包括你自己，所以不能算进去。如果是分开报税，请从这里删除它。",
  "problem.w2_code_not_covered":
    "{document_id}第 {box} 格有代码 {w2_code}，TaxFill 不计算它带来的影响。W-2 背面有代码的说明。",
  "problem.box_14_not_covered":
    "{document_id}第 {box} 格有 TaxFill 不认识的内容。请对照原件，或者问雇主它代表什么。如果它不属于第 15 格的那个州，请把州名的缩写写在前面，比如“NJ DI”。",
  "problem.negative_amount": "{document_id}第 {box} 格是负数，TaxFill 不计算这种情况。请核对原件。",
  "problem.negative_amount.named": "{document_id}的“{box}”是负数，TaxFill 不计算这种情况。请核对原件。",
  "problem.paystub_of_another_year": "{document_id}上的发薪日期不在 {year} 年。请核对原件，或者输入 {year} 年的工资单。",
  "problem.paystub_does_not_show":
    "这份报税表需要 W-2 第 {box} 格的内容，而工资单上没有（{document_id}）。输入 W-2 以后，TaxFill 就可以继续。",
  "problem.pay_schedule_not_covered":
    "发薪日固定时，TaxFill 才能算出还没有发的工资（{document_id}）。输入 W-2 以后就可以继续。",
  "problem.taxable_scholarship_not_covered":
    "TaxFill 目前还不能计算有应税奖学金的报税表。你的 Form 1042-S 第 1 格是 16（奖学金），而第 3a 格没有写明税收协定免税（代码 04）。",
  "problem.income_code_not_covered":
    "{document_id}第 1 格的收入代码（Income code）是 {income_code}，TaxFill 不计算这种收入。",
  "problem.item_not_covered": "你说这一年有这种情况：{item}。TaxFill 目前还不计算它，所以不显示数字，以免漏掉这一项。",
  "problem.item_not_covered.interest_or_dividends":
    "你说有利息或股息没有在这里输入税表。如果是国外银行的利息，请在文件页面填“国外银行利息”。美国银行的少量利息可以当作 Form 1099-INT 输入。填好以后，请取消这一项。其他没有税表的利息或股息，TaxFill 不计算。",
  "problem.property_sale_not_covered":
    "你卖过房子、土地或其他财产。对美国税务居民来说，国外的房产赚了钱也要算；自己住过的房子，赚的钱可能部分或全部免税。TaxFill 目前还不计算这一项，所以不显示数字。",
  "problem.year_not_covered": "TaxFill 在这里不计算 {year} 年的报税表。",
  "problem.year_not_over": "{year} 年还没有结束，数字还可能变化。",
  "problem.residency_not_settled":
    "还没有确定你是税务居民还是非税务居民，而这决定了用哪种表。“税务居民身份”页面会说明还缺什么。",
  "problem.residency_not_covered": "你这一年的税务身份是：{residency}。这个计算不支持这种情况。",
  "problem.pay_without_w2_not_covered": "没有雇主发的、写在 W-2 上的工资时，TaxFill 无法计算这份报税表。",
  "problem.pay_paper_missing":
    "你在 {year} 年有工作，但这里还没有工资的数字。请输入 W-2 表；如果还没收到，就输入最新一份工资单。",
  "problem.left_before_year_end":
    "你在美国的时间似乎到{last_day}就结束了。税务居民身份也可能在那时结束，这一年就要分成两段。TaxFill 不计算这种情况，可以请专业报税人士帮忙。",
  "problem.section_6013_election_not_covered": "另一个程序在这里记录了你们夫妻选择按税务居民处理（税法第 6013 条）。记录没有写明是哪一种选择，所以 TaxFill 没法用它计算。",
  "problem.joint_statement_unknown": "还不知道你们这次或以前合报时有没有附上签名的声明。夫妻中至少有一位不是全年都是税务居民时，合报需要这份声明。缺少这个回答，就算不出数字。",
  "problem.filing_status_not_covered":
    "报税身份是“{filing_status}”时，TaxFill 不计算这份报税表。非税务居民只支持单身（Single）和夫妻分报（Married filing separately）。",
  "problem.dependents_not_covered":
    "TaxFill 在这种报税表上不计算受抚养人（Dependent）。对非税务居民来说，主要是家在加拿大、墨西哥、韩国或印度的人才会用到。",
  "problem.dependents_of_a_dependent_not_covered":
    "别人可以把你报成受抚养人，所以你自己不能再列受抚养人。请再看一下这两个回答。",
  "problem.claimed_as_dependent_not_covered":
    "非税务居民如果能被别人报成受抚养人，会有专门的规则，TaxFill 不计算这种情况。",
  "problem.age_65_not_covered": "65 岁或以上的人，在这种报税表上有一项额外的扣除，TaxFill 不计算它。",
  "problem.unlisted_child_not_covered":
    "有孩子和你同住，但没有列在名单里。这可能影响你的报税身份，TaxFill 不计算这种情况。",
  "problem.child_elsewhere_not_covered":
    "这一年{person}和你同住的时间没有超过一半。可能适用父母分开居住的规则，TaxFill 不计算这种情况。",
  "problem.spouse_not_resident_all_year": "你的配偶不是全年都是税务居民。这种情况下，要两个人都作一项选择才能合报，而按这里填的内容，没有这项选择。",
  "problem.community_property_not_covered":
    "在夫妻共同财产州（Community property state），夫妻或登记的同居伴侣可能要各自申报对方工资的一半。TaxFill 不计算这种拆分。",
  "problem.itemizing_may_be_larger":
    "你填的支出加起来可能比标准扣除更多。TaxFill 还不能确定，所以不显示数字。请填写这些支出的金额。",
  "problem.itemized_deductions_not_covered": "按这些金额，TaxFill 算不出分项扣除（Itemized deductions，Schedule A）。",
  "problem.other_itemized_not_covered":
    "你在“其他可以扣除的支出”里填了金额，TaxFill 不知道该用哪条规则。改成 0，就可以看到不含这一项的数字。",
  "problem.mortgage_interest_limit_not_covered":
    "房贷利息只有一部分可以扣除。计算用的工作表在国税局第 936 号出版物（Publication 936）里，TaxFill 不计算。",
  "problem.mortgage_interest_limit_while_married":
    "按你的回答，房贷利息只有一部分可以扣除。计算用的工作表在国税局第 936 号出版物（Publication 936）里，TaxFill 不计算。你已婚，又没有和配偶合报，所以这里的贷款限额是 37.5 万美元，2017 年 12 月 16 日以前的贷款是 50 万美元。第 936 号出版物和 Schedule A 的说明只写了夫妻分报适用这些限额，单看这句话，限额是 75 万美元和 100 万美元。如果你的贷款没有超过这个数，又全部用在房子上，利息就可以全部扣除。",
  "problem.gifts_of_property_not_covered": "捐出的物品超过 500 美元，需要填 Form 8283，TaxFill 不支持这张表。",
  "problem.gifts_over_limit_not_covered": "你的捐款相对收入来说比较多，可能有上限，TaxFill 不计算这种情况。",
  "problem.charity_limit_not_covered": "你的捐款超过了收入的 20%，可能有上限。对非税务居民，TaxFill 不计算这种情况。",
  "problem.state_tax_limit_not_covered":
    "你的州税和地方税超过了可以扣除的上限，或者收入较高使上限降低了。TaxFill 在这种报税表上不计算这种情况。",
  "problem.excess_deferral_possible":
    "W-2 上存进 401(k) 等计划的钱，似乎超过了每年的上限。请对照原件看第 12 格。如果数字和原件一样，请尽快问计划的管理方怎样取出多存的部分。",
  "problem.trump_account_contributions_over_limit":
    "W-2 上，雇主存进 Trump account 的钱（第 12 格，代码 TA）超过了每年的上限。超出的部分要交税，TaxFill 不计算这种情况。",
  "problem.excess_social_security_not_covered":
    "几个雇主预扣的社会安全税加起来超过了全年上限。对分成两段的年度，TaxFill 不计算怎样拿回多出的部分。",
  "problem.savers_credit_may_be_due":
    "你往退休计划里存了钱，按你的收入可能可以用退休储蓄抵免（Saver’s credit，Form 8880）。TaxFill 不计算这项抵免，所以不显示数字，以免漏掉它。",
  "problem.eic_after_disallowance_not_covered":
    "国税局曾经拒绝过你的低收入工作者抵免（EIC）。再次申请需要 Form 8862，TaxFill 不支持这张表。",
  "problem.credit_after_disallowance_not_covered":
    "国税局曾经拒绝过你的子女抵免或教育抵免。再次申请需要 Form 8862，TaxFill 不支持这张表。",
  "problem.federal_public_benefit_undecided":
    "你的抵免中有 {amount} 超过了这份报税表上的所得税。只有你（合报时你的配偶也可以）是美国公民、美国国民或“合格外国人”（Qualified alien，例如绿卡持有人），国税局才会付这部分。先确定这一点，TaxFill 才显示数字。",
  "problem.alternative_minimum_tax_not_covered":
    "可能还要按另一种方法算税，叫替代性最低税（Alternative minimum tax，Form 6251）。TaxFill 不计算它。",
  "problem.alternative_minimum_tax_while_married":
    "可能还要按另一种方法算税，叫替代性最低税（Alternative minimum tax，Form 6251）。TaxFill 不计算它。你的报税身份是“户主”，但对这项税来说，法律仍把你当作已婚而没有合报的人，所以免税额（Exemption）最多是 {exemption}。Form 6251 上给“户主”写的是 {amount}，单看这个数，表上可能算不出税。",
  "problem.child_unearned_income_tax_not_covered":
    "因为你的年龄，以及利息或股息的金额，一部分税可能要按父母的税率计算（Form 8615）。TaxFill 不计算这种情况。",
  "problem.interest_adjustments_not_covered": "你的利息需要调整，TaxFill 不计算这种调整。",
  "problem.dividend_adjustments_not_covered": "你的股息需要调整，TaxFill 不计算这种调整。",
  "problem.nondividend_over_basis_not_covered":
    "Form 1099-DIV 第 3 格的钱超过了买股票的成本。超出的部分要按收益交税，TaxFill 不计算。",
  "problem.sales_adjustments_not_covered": "有些卖出的投资需要调整，比如调整成本。TaxFill 不计算这种调整。",
  "problem.sales_not_covered":
    "根据填写的内容，TaxFill 算不出{documents}上的卖出收益。如果原件上列了好几笔，请分别输入每一笔的日期、卖出金额和成本。",
  "problem.sale_in_another_year":
    "{document_id}上有一笔卖出的日期在别的年份。请核对日期。如果和原件一样，这笔卖出应该写在那一年的报税表上。",
  "problem.share_paper_not_clear": "有两份同一天的文件都对得上{document_id}，而券商写的成本和哪份都不一致。TaxFill 看不出卖的是哪一批。请看券商列出的卖出明细。",
  "problem.share_cost_not_shown": "这里没有材料能说明{document_id}上的股票调整后的成本。请找 Form 1099-B 后面的几页，或者得到股票那天的确认单。找不到可以问券商。",
  "problem.share_source_not_covered": "TaxFill 不计算{document_id}上股票的这种来源。如果有几种来源，请每种分开输入一笔卖出。",
  "problem.small_company_shares_not_covered": "{document_id}上的收益，可能因为是小公司的股票而部分或全部免税。TaxFill 不计算这种情况，可以请专业人士帮忙。",
  "problem.section_83b_copy_needed": "{document_id}上的股票，你寄过 section 83(b) election。没有副本就不知道成本是多少。雇主那里应该有一份，拿到后请修改回答。",
  "problem.option_kind_not_clear": "没有文件能说明{document_id}上的股票来自哪一种期权。激励性股票期权（ISO）有 Form 3921，普通期权在 W-2 第 12 格有代码 V。请补上文件，或者问雇主。",
  "problem.option_shares_not_all_sold": "{document_id}上有 {shares} 股，而你输入的卖出里只有其中的 {sold} 股。你回答说没有留下股票。请补上缺少的 Form 1099-B，或者修改回答。",
  "problem.lot_with_a_loss_in_a_total": "{document_id}是几笔卖出的合计，其中至少有一笔亏损。请把每一笔分开输入，写上日期、金额和成本。",
  "problem.share_lots_apart": "从填写的内容看不出{document_id}上的股票当初花了多少钱。请把每一笔卖出分开输入，写上日期和第 1e 格的成本，并补上 Form 3921 或 3922。",
  "problem.share_costs_disagree": "{document_id}上的股票，你填的调整后成本是 {adjusted}，而按 Form 3921 或 3922 算出来是 {worked}。请再看一遍，改掉有错的那一处。",
  "problem.incentive_shares_kept_not_covered":
    "你行使了激励性股票期权（ISO），得到的股票过了那年年底还没有卖。这可能要交替代性最低税（Alternative minimum tax，Form 6251），而 TaxFill 不为这类股票计算。可以请专业人士帮忙。",
  "problem.share_pay_from_abroad_not_covered": "{document_id}上的股票，有一部分是在美国以外工作得到的。这时成本怎么算，规定并不清楚，所以 TaxFill 不计算这笔卖出。可以请专业人士帮忙。",
  "problem.share_pay_not_on_w2": "按填写的内容，{document_id}上的股票有 {amount} 的股票收入不在任何 W-2 上。这笔钱应该由雇主写进 W-2。请再找一找。也可能是调整后的成本里有同一年另一笔卖出因为洗售（Wash sale）转来的亏损，那不是工资。这时请填不含这笔亏损的成本，TaxFill 会自己加上。确实少了工资的话，再请雇主出更正的表（W-2c）。",
  "problem.share_pay_not_on_w2.paystub": "按填写的内容，{document_id}上的股票有 {amount} 的股票收入不在工资单上。这笔钱应该由雇主写进那一年的 W-2。也可能是调整后的成本里有同一年另一笔卖出因为洗售（Wash sale）转来的亏损，那不是工资。这时请填不含这笔亏损的成本，TaxFill 会自己加上。确实少了工资的话，请看更新的工资单，或者问雇主什么时候会加上。",
  "problem.share_pay_over_w2": "按你的回答，{document_id}上的股票有 {amount} 的股票收入算进了 W-2 的第 1 格。这种收入不会写进第 5 格，而从这几格的金额看，最多只有 {room}。请再看一遍 W-2，改掉有错的地方。",
  "problem.loss_replaced_in_ira_not_covered": "{document_id}上的股票是亏本卖出的，又在 IRA 里买了新的。TaxFill 不计算这种情况，可以请专业人士帮忙。",
  "problem.wash_sale_chain_not_covered": "{document_id}上的亏损要转到{other}上的股票里。只看这些卖出的日期，还不能确定这笔亏损怎么算、什么时候算，TaxFill 不会去猜。可以请专业人士帮忙。",
  "problem.days_of_an_earlier_year_not_covered": "转到{document_id}上的股票里的亏损，本身已经包括往年卖出因为洗售（Wash sale）转来的亏损。往年卖出的股票持有的天数也要算进来，但这里的文件上都没有。加起来有没有超过一年，会影响税额，所以 TaxFill 不给出数字。专业人士可以根据那一年的文件计算。",
  "problem.split_around_loss_not_covered": "公司在 {date} 拆分了股票，正好在{document_id}上的亏损卖出，和新股票得到或卖出的日子之间。这时股数怎么对应，规定并不清楚，所以 TaxFill 不计算这种情况。可以请专业人士帮忙。",
  "problem.last_year_loss_in_some_new_shares_not_covered": "按你对{document_id}的回答，{date} 得到的 {came} 股里，有 {shares} 股接收了上一年卖出因为洗售（Wash sale）转来的亏损。这些股票不能再接收今年的亏损，其余的可以。只有同一天得到的股票全部接收过，或者都没有接收过，TaxFill 才能计算。如果 {came} 股全部接收过，或者都没有，请修改回答。不是的话，可以请专业人士帮忙。",
  "problem.last_year_loss_in_some_shares": "{document_id}上只有一部分股票的成本里有往年卖出因为洗售（Wash sale）转来的亏损。现在能算多少亏损，要看每一股的成本，所以 TaxFill 不把它们合在一起计算。如果券商的明细把有这笔亏损的股票单独列出，请把它们作为单独的一笔卖出填写。没有的话，可以请专业人士帮忙。",
  "problem.other_shares_day_outside": "你为{document_id}上的卖出填了 {date} 得到的其他股票，而这笔卖出只看 {first} 到 {last}。请核对日期。",
  "problem.other_shares_differ": "{date} 得到的其他股票，你为{document_id}上的卖出填的股数，和为{other}上的卖出填的不一样。这是同一批股票，请改掉有错的那个数。",
  "problem.deferred_share_pay_not_covered": "W-2 第 12 格的代码 GG 或 HH 表示，有些股票的税推迟到了以后的年度。TaxFill 不计算这种情况下的股票卖出。可以请专业人士帮忙。",
  "problem.stay_under_a_year_not_covered": "你原本打算待一年或更短，又卖出了股票。收益要不要在美国交税，还要看 TaxFill 没有问到的情况。可以请专业人士帮忙。",
  "problem.too_many_sales": "卖出的笔数超过了 Schedule NEC 上的五行。TaxFill 不生成需要另附的明细。",
  "problem.schedule_b_not_covered":
    "这份报税表需要 Schedule B，也就是利息和股息的清单。TaxFill 在这种报税表上不计算它。",
  "problem.foreign_account_income_not_covered": "按你的回答，你的国外账户里除了银行存款，还有或者可能还有别的产品。理财、基金、股票和保险在美国税法上另有规定，常常要填 Form 8621。TaxFill 不计算这些，如果当作普通利息来算，数字会是错的。请在银行 App 里查清楚是什么产品，或者咨询专业报税人士。",
  "problem.foreign_trust_not_covered":
    "涉及美国以外的信托，可能需要多交 Form 3520 等表，漏交的罚款很高。请咨询专业报税人士。",
  "problem.foreign_tax_credit_not_covered":
    "你的外国税收抵免（Foreign tax credit）需要 Form 1116，TaxFill 不支持这张表。如果不申请这项抵免，TaxFill 可以继续计算，由你决定。",
  "problem.tips_beyond_box_7_not_covered":
    "{person}的小费超过了 W-2 第 7 格的数字。超出的部分需要另外的记录或表格，TaxFill 不支持。",
  "problem.tips_beyond_code_tp_not_covered":
    "{person}的小费超过了 W-2 第 12 格代码 TP 的数字。超出的部分需要另外的记录或表格，TaxFill 不支持。",
  "problem.too_many_employers_not_covered":
    "Schedule 1-A 上只能写五个雇主，而这一项的雇主更多：{item}。TaxFill 不生成需要另附的那一页。",
  "problem.tips_over_wage_base_not_covered":
    "{person}的工资超过了社会安全税的全年上限，W-2 第 7 格可能没有包括全部小费。TaxFill 不计算这种情况。",
  "problem.care_benefits_on_separate_return_not_covered":
    "W-2 第 10 格有受抚养人照护福利（Dependent care benefits）。夫妻分报时，免税的部分要看配偶的收入，TaxFill 不计算。",
  "problem.care_benefits_over_limit_not_covered":
    "{person}的 W-2 第 10 格超过了每年的上限。TaxFill 不计算超出部分怎样交税。",
  "problem.care_for_unlisted_person_not_covered":
    "你说付过照护费用，但名单上的人都没有这项费用。请补上这个人，或者修改关于照看孩子的回答。",
  "problem.separated_spouse_care_not_covered":
    "有些和配偶分开住的人，夫妻分报时也可以用照护抵免。TaxFill 不计算这种情况。",
  "problem.student_or_disabled_spouse_not_covered":
    "在照护抵免上，全日制上学或生活不能自理的配偶可以当作有一定的收入（关于：{person}）。TaxFill 不计算这种情况。",

  // Why there is no figure: nonresidents and split years
  "problem.treaty_claim_not_covered": "你选择的税收协定待遇，TaxFill 不能计算。它只支持已收录国家的学生的工资和奖学金。其他情况可以请专业报税人士计算。",
  "problem.treaty_status_changed": "你的签证身份在这一年里变过。TaxFill 不计算只适用于一部分时间的这项协定待遇。",
  "problem.treaty_amount_over_limit":
    "1042-S 上的免税工资，超过了协定一年允许的金额。请联系雇主或学校核对，这张表可能需要更正。",
  "problem.treaty_time_limit_over":
    "你的国家的税收协定对学生只适用有限的年数。按你的回答，这段时间已经过了。请再看一下那个回答，或者选择不申请。",
  "problem.treaty_rate_not_covered":
    "TaxFill 没有收录这种收入的协定税率：{income}。可以选择不申请协定税率，或者咨询专业报税人士。",
  "problem.treaty_gain_exemption_not_covered":
    "有些税收协定规定卖出投资的收益不用交税，但有例外。TaxFill 不计算这项待遇。",
  "problem.dividend_source_not_covered":
    "你的股息有一部分不是美国公司付的。TaxFill 在非税务居民的报税表上不计算这部分。",
  "problem.interest_not_covered":
    "对非税务居民，TaxFill 只计算银行利息，以及交过 Form W-8BEN 的国债利息。{document_id}上有其他利息。",
  "problem.royalty_not_covered": "对非税务居民，TaxFill 不计算这种版税。",
  "problem.investment_income_not_covered": "你有利息、股息、版税或卖出投资的收入，而这个计算只适用于工资和奖学金。",
  "problem.no_investment_income": "这个计算适用于有投资收入的非税务居民，而你没有输入这类收入。",
  "problem.first_year_choice_made":
    "你作了“首年选择”（First-Year Choice），这一年分成了两段，所以不适用全年非税务居民的计算。",
  "problem.first_year_choice_not_available": "按你的在美天数，这份报税表不能作“首年选择”（First-Year Choice）。请再看一下填写的天数，以及关于这个选择的回答。",
  "problem.first_year_choice_waits":
    "作了“首年选择”（First-Year Choice）的报税表，现在还不能交。最早要到{day}才能寄出，前提是到那时为止一直待在美国。在那之前，按时提交 Form 4868 可以延期。表上算出的税要随它一起付清，这个选择算不算数可能要看这笔税有没有付。",
  "problem.first_year_choice_waits.open":
    "作了“首年选择”（First-Year Choice）的报税表，现在还不能交。要等第二年的天数达到要求以后才能寄出，具体哪天还不知道。在那之前，按时提交 Form 4868 可以延期。表上算出的税要随它一起付清，这个选择算不算数可能要看这笔税有没有付。",
  "problem.first_year_choice_waits.late": "作了“首年选择”（First-Year Choice）的报税表，现在还不能交。最早要到{day}才能寄出，前提是到那时为止一直待在美国。",
  "problem.first_year_choice_waits.open_late": "作了“首年选择”（First-Year Choice）的报税表，现在还不能交。要等第二年的天数达到要求以后才能寄出，具体哪天还不知道。",
  "problem.first_year_choice_year_not_covered":
    "你自己单独报税并作“首年选择”（First-Year Choice）时，TaxFill 还不能计算 {year} 年的报税表。这不等于你不能作这个选择。",
  "problem.dual_status_not_covered":
    "按这些金额，TaxFill 算不出这个分成两段的年度，比如需要交额外的投资收入税。可以请专业报税人士帮忙。",
  "problem.internal_check_failed":
    "TaxFill 对 {form} 的自我检查没有通过，所以不显示任何数字。这是 TaxFill 的问题，不是你填错了。你可以报告这个问题，不需要附上自己的资料。",
  "problem.treaty_exempt_pay_not_settled": "你选择按税收协定让一部分工资免税。国税局的说明里没有讲清楚，这部分工资在这一项上怎么算：{about}。所以 TaxFill 不显示数字。",

  // Notes beside the figures
  "note.other": "关于这些数字还有一条说明。代码：{code}",
  "note.underpayment_penalty_not_figured":
    "按这些数字，你需要补交 1,000 美元或以上，可能还有平时交税太少的罚款（第 38 行，Form 2210）。TaxFill 没有计算这笔罚款。国税局可以自己算出来，再寄账单给你。",
  "note.one_employer_withheld_too_much_social_security":
    "有一个雇主预扣的社会安全税超过了全年上限（{document_id}）。这笔钱不能通过报税表拿回来，请向雇主要。",
  "note.year_not_over_yet":
    "这一年到 {until} 才结束，所以这里的数字是估算。估算时假设你填的情况不再变化。如果你今天在美国，就假设你会一直待到年底，你填写的行程除外。",
  "note.projected_from_paystub":
    "还没有 W-2，所以这里用的是{documents}：今年到现在的工资和税，再加上剩下每个发薪日同样的数字。收到 W-2 后请输入，它会代替工资单。",
  "note.newer_paystub_exists": "{documents}上的发薪日期之后，又发过工资。改用最新一份工资单的数字，估算会更接近实际。",
  "note.pay_days": "加上了 {count} 个发薪日（{dates}）。",
  "note.pay_days.passed": "加上的发薪日里，已经过了 {count} 个。",
  "note.pay_days.none": "这一年没有剩下的发薪日了。",
  "note.drafts_used": "国税局这一年的表格和说明还没有全部定稿。{forms} 上的数字用到了草稿，以后还可能变化。",
  "note.work_authorization_not_answered":
    "报税表第 1 页问你是不是美国公民、美国国民，或者可以在美国合法工作。这里还没有回答，所以 TaxFill 没有勾选那一格。它不影响金额。",
  "note.main_home_not_answered":
    "报税表第 1 页有一格：如果这一年一半以上的时间，你的主要住处（合报时还有你配偶的）在美国，就要勾选。这里还没有回答，所以 TaxFill 没有勾选。它不影响这里的金额。",
  "note.federal_public_benefit_not_paid":
    "抵免中有 {amount} 没有算进来（Schedule 3-A）。它超过了你的所得税，只有你（合报时你的配偶也可以）是美国公民、美国国民或“合格外国人”（Qualified alien，例如绿卡持有人），国税局才会付这部分。以你第一次申请这些抵免的那天为准。之后身份再改变，这一年的这笔钱也补不回来。如果你预计身份会改变，也可以先不申请这些抵免，等身份改变以后，在规定的期限内用更正申报表（Form 1040-X）再申请。这样做的话，整项抵免都要先不申请，包括现在就能减税的那部分。哪一种对你更好，建议咨询专业人士。",
  "note.treaty_exemption_not_claimed":
    "你的国家和美国有税收协定，可能适用于你的部分收入。这里的数字没有用到它。要不要申请，由你决定。",
  "note.treaty_not_checked":
    "TaxFill 没有收录你的国家的税收协定，所以没有检查。国税局第 901 号出版物（Publication 901）列出了各国的协定。",
  "note.treaty_green_card_not_checked":
    "有些税收协定在学生成了税务居民以后，仍然可以让一部分工资免税，拿了绿卡也一样，比如中美协定。TaxFill 不知道你的国籍，所以没有检查这一点。国税局第 519 号出版物（Publication 519）里有说明。",
  "note.treaty_teacher_not_checked":
    "按你的国家和美国的税收协定，老师和研究人员的工资可以在一段时间内免税。从 H-1B 或 O-1 签证看不出你是不是这种情况，所以 TaxFill 没有检查。如果你在大学或类似的机构教书或做研究，请看国税局第 901 号出版物（Publication 901）。",
  "note.closer_connection_not_considered":
    "如果你这一年在美国不到 183 天，而且和另一个国家的联系更密切，仍然可能算非税务居民（Form 8840）。这里的数字没有考虑这一点。",
  "note.capital_loss_left_for_next_year":
    "你卖出投资的亏损，今年没有全部用完。留到下一年的部分：短期 {short_term}，长期 {long_term}。请记下来。",
  "note.share_cost": "这里，{document_id}上股票的成本是 {cost}：{parts}。",
  "note.share_cost.paid": "你付的 {amount}",
  "note.share_cost.pay": "已当作工资计税的 {amount}",
  "note.share_cost.on_return": "不在任何 W-2 上、由这份报税表补上的股票收入 {amount}",
  "note.share_cost.added": "另一笔卖出因为洗售（Wash sale）转来的亏损 {amount}",
  "note.share_cost.and": "，加上",
  "note.share_cost.each": "平均每股 {amount}，请和得到股票那天的价值比一比。",
  "note.share_cost.printed": "券商的表上写的是 {amount}。",
  "note.share_cost.no_cost": "券商的表上没有写成本。",
  "note.share_paid_is_whole_cost": "{document_id}上的股票，你付的 {paid} 就是这里的全部成本，也就是说没有任何部分当作工资计过税。请核对这是你自己付的钱，而不是股票的价值。",
  "note.share_pay_over_label": "按你的回答，你卖出的股票（{documents}）一共有 {amount} 的股票收入，而 W-2 上只写了 {printed}。如果当作工资计税的没有这么多，这里的成本就偏高，税会少算。请把两边再看一遍。",
  "note.order_of_sales_can_matter": "{date} 有几笔卖出是亏损的，新股票只接收了其中一部分：{documents}。现在能算哪一笔亏损，要看当天成交的先后。TaxFill 按得到股票的先后计算。如果券商的确认单上是别的顺序，请问专业人士。",
  "note.last_year_loss_not_added": "按你的回答，{document_id}上的股票接收了上一年卖出因为洗售（Wash sale）转来的亏损。TaxFill 没有把这笔亏损加进去。请看一下成本里是不是已经有了，没有的话，税就会多算。如果你填过调整后的成本，可以把亏损加在那里。",
  "note.new_shares_taken_last_year": "按你对{document_id}的回答，{date} 得到的 {shares} 股全部接收过上一年卖出因为洗售（Wash sale）转来的亏损，所以 TaxFill 没有把今年的亏损转给它们。请核对上一年的 Form 8949 上有没有这笔亏损和代码 W。如果那其实是今年的卖出，这里的税可能会少算。",
  "note.earlier_loss_can_hold_pay": "你为{document_id}填的往年转来的亏损是 {amount}。但第 1e 格只比得到股票那天的价值高 {room}。多出来的部分可能是购股计划的折扣，而折扣已经在成本里了。算两次的话，税就会少算。请再看一下卖出那一年的 Form 1099-B 第 1g 格。",
  "note.earlier_loss_can_hold_this_year": "你为{document_id}填的往年转来的亏损是 {amount}。但{other}的第 1g 格还写着今年卖出的洗售（Wash sale）亏损 {printed}，券商可能把它也加到了第 1e 格里。这笔亏损 TaxFill 会自己计算。如果你填的金额包括了它，就会算两次，税会少算。请再看一下卖出那一年的 Form 1099-B 第 1g 格。",
  "note.term_by_the_days": "{document_id}的第 2 格写的是长期，但按日期，这些股票只持有了一年或更短。TaxFill 按日期算。如果往年卖出的亏损因为洗售（Wash sale）转到了这批股票里，当时卖出的股票持有的天数也要算进来。这时盈利要交的税可能比这里算的少。",
  "note.new_shares_in_a_total": "你为{document_id}填的其他股票，TaxFill 都当作还没有卖出，所以转到它们里面的亏损今年不算。如果其中有些已经在几笔合计的卖出里卖掉了（{documents}），那部分亏损今年就能算。这时请把那份合计分成一笔一笔输入，否则税会多算。",
  "note.share_cost_far_from_price": "{document_id}上的股票，调整后的成本是 {adjusted}，卖出金额是 {amount}，相差很大。请核对填的是不是这一笔的成本，而不是整份文件的合计，也不是一股的成本。",
  "note.list_of_lots_needed": "{document_id}是几笔卖出的合计。报税表后面要附一份明细，写明每一笔的日期、金额、成本和调整。券商的明细如果包括 Form 8949 各栏的内容，也可以用。TaxFill 不生成这份明细。",
  "note.share_price_fell_or_split": "{document_id}上的股票，得到时每股值 {value}，卖出时是 {price}。如果公司在这期间拆分过股票，这里的成本就偏高了。请核对关于拆分的回答。",
  "note.form_3922_box_8_worked_out": "{document_id}的第 8 格是空的。按其他几格推算，在计划开始那天每股的价格是 {price}，这里用的是这个数。",
  "note.share_pay_added": "你卖出的股票（{documents}）有 {amount} 的股票收入不在任何 W-2 上。它仍然要交税，所以写在 Schedule 1 第 8k 行，同时算进了成本。请先问雇主会不会出更正的 W-2（Form W-2c）。如果那上面有这笔钱，请修改回答。",
  "note.share_pay_added.paystub": "你卖出的股票（{documents}）有 {amount} 的股票收入不在工资单上。它仍然要交税，所以写在 Schedule 1 第 8k 行，同时算进了成本。拿到 W-2 后，请看上面有没有这笔钱，有的话再修改回答。",
  "note.share_pay_may_be_on_w2": "按你的回答，{document_id}上的股票有 {amount} 的股票收入不在任何 W-2 上。但 W-2 第 1 格正好比第 5 格多这么多，可能已经算在里面了。那样的话，这里就重复计税了。请问一下雇主。",
  "note.share_loss_rests_on_answer": "{document_id}上有 {amount} 的亏损，只有在 {first} 到 {last} 之间，除了文件上和你填写的以外，没有再得到同一家公司的股票时才能算。这期间归属的 RSU 也要算在内。",
  "note.share_pay_rests_on_answer": "{document_id}上的期权股票，卖出价低于得到时的价值，所以这里算作工资的部分少了 {amount}。只有在 {first} 到 {last} 之间，除了文件上和你填写的以外，没有再得到同一家公司的股票时才是这样。",
  "note.wash_sale_keep": "{document_id}上有 {amount} 的亏损现在不能算。它转到另外 {shares} 股的成本里，这些股票的持有时间也多算 {days} 天。请记下来，以后卖出时会用到。",
  "note.wash_sale_keep.no_days": "{document_id}上有 {amount} 的亏损现在不能算。它转到另外 {shares} 股的成本里。请记下来，以后卖出时会用到。",
  "note.wash_sales_worked_out": "洗售（Wash sale）由 TaxFill 重新计算。现在不能算的亏损，这里是 {amount}，第 1g 格写的是 {printed}（{documents}）。这笔亏损没有消失，它在新股票的成本里。",
  "note.bought_loss_without_wash_sale": "你自己买的股票有 {amount} 的亏损，这里算进去了（{documents}）。如果雇主也给你这家公司的股票，其中一部分现在可能不能算。雇主的名字可能和公司不一样，比如 Google 和 Alphabet。这种情况下，请修改“怎么得到这些股票”的回答。",
  "note.broker_loss_not_in_cost": "{other}的第 1g 格写着洗售（Wash sale）亏损。按你的回答，其中 {amount} 不在{document_id}上的股票成本里。如果券商其实加进去了，这里就算了两次，税会少算。请再核对一次成本。",
  "note.loss_told_not_in_cost": "另有卖出是亏损的，这笔亏损该算在哪里，由 TaxFill 自己计算（洗售，Wash sale）。按你的回答，其中最多有 {amount} 不在券商给出的成本里（{documents}）。即使第 1g 格是空的，券商也可能已经加进去了。那样这里就算了两次，税会少算。如果股票是雇主给的，请拿调整后的成本和得到股票那天的价值比一比。如果是自己买的，请拿第 1e 格和你付的钱比一比。",
  "note.broker_loss_taken_out": "按你的回答，TaxFill 从{document_id}的调整后的成本里减去了另一笔卖出的亏损 {amount}，剩下 {cost}。这应该是得到股票那天，这些股票一共值多少钱。如果当时值得更多，说明调整后的成本里没有这笔亏损，税就会多算。这时请把回答改成 0。",
  "note.adjusted_cost_below_box_1e": "{document_id}调整后的成本是 {adjusted}，第 1e 格却更多，是 {printed}。第 1e 格里可能有另一笔卖出因为洗售（Wash sale）转来的亏损，而调整后的成本里没有。这样税就会多算。是这种情况的话，请把那笔亏损加进调整后的成本。",
  "note.earlier_loss_not_asked": "{document_id}调整后的成本里，可能有往年卖出因为洗售（Wash sale）转来的亏损。如果你在得到这批股票前后 30 天内，亏损卖出过同一家公司的股票，就有这种可能。W-2 上的股票收入足够抵上全部成本，所以 TaxFill 没有问，把成本都当作工资。如果有这样的亏损，当时卖出的股票持有的天数也要算进来，这里的长期或短期就可能不对。如果只有一部分股票接收了亏损，税还可能少算。请看一下卖出那一年的 Form 1099-B 第 1g 格。",
  "note.loss_under_a_gain":
    "{document_id}上的股票合起来没有亏损。但它们的成本里，可能有往年卖出因为洗售（Wash sale）转来的亏损，而且可能只在其中一部分股票里，那部分股票单独算就可能是亏的。如果你在 {first} 到 {last} 之间还得到过这家公司的其他股票，这部分亏损现在可能不能算，这里的税就可能少算了。TaxFill 没有问这一点。券商的明细上有每股的成本。",
  "note.days_of_an_earlier_year_missing": "转到{document_id}上的股票里的亏损，本身已经包括往年卖出因为洗售（Wash sale）转来的亏损。往年卖出的股票持有的天数也要算进来，但这里的文件上都没有。TaxFill 按持有一年或更短处理。不管算长期还是短期，今年的税都一样。如果有亏损留到明年，它可能属于长期。",
  "note.wash_sale_smaller_than_box_1g": "{document_id}的第 1g 格写的洗售（Wash sale）亏损是 {printed}，按调整后的成本是 {amount}。报税表后面要附一份说明，解释为什么不同，TaxFill 会写好。",
  "note.care_provider_needed":
    "照护抵免还需要照护者的姓名、地址和税号（Form 2441 第一部分，Part I）。缺少这些，国税局可以拒绝。",
  "note.care_statement_needed": "Form 2441 只能写三个人，其他人要写在另附的说明里。",
  "note.child_credit_income_too_high":
    "你的收入超过了子女税收抵免（Child tax credit）和其他受抚养人抵免的范围，所以这里是 0。",
  "note.dependents_statement_needed": "表上只能写四位受抚养人，其他人要写在另附的说明里。",
  "note.education_credits_income_too_high": "你的收入超过了教育抵免（Education credits）的范围，所以这里是 0。",
  "note.education_credits_need_a_work_number":
    "从 2026 年起，要有可以用来工作的社会安全号（Social Security number）才能用教育抵免。按你的回答没有这样的号码，所以这里是 0。夫妻合报时，有一位有就够了。",
  "note.student_needs_a_work_number":
    "从 2026 年起，受抚养人本人要有可以用来工作的社会安全号，学费才能带来抵免。按你的回答，{person}没有这样的号码，所以没有算进来。",
  "note.school_not_eligible": "{person}的学费没有算进来，因为按你的回答，那所学校的学生不能申请美国联邦助学金。",
  "note.student_needs_a_number": "{person}的学费没有算进来。教育抵免要求学生本人有美国税号，而按你的回答没有。",
  "note.education_credits_not_for_a_dependent":
    "有人把你报成了受抚养人，所以你不能用教育抵免。报你的那个人可能可以用。",
  "note.education_credits_not_on_separate_return": "夫妻分报时不能用教育抵免。",
  "note.care_credit_needs_a_joint_return":
    "照护抵免（Child and dependent care credit）只给未婚的人和合报的夫妻。你的配偶是非税务居民，这可能让你可以用“户主”身份，但不能让你用这项抵免，所以没有算进来。如果最后六个月分开住，只有承担了被照护的人所住的家一半以上开支的人才能用。",
  "note.care_costs_left_out":
    "你付的照护费在这里没有带来抵免。只有照护未满 13 岁的受抚养子女，或者和你同住、生活不能自理的人才算，而且不能是付给你的配偶、孩子的另一位家长、你自己未满 19 岁的孩子，或者你可以报成受抚养人的人的钱。",
  "note.education_credits_need_a_joint_return": "你的配偶是非税务居民，你们又没有合报，所以你不能用教育抵免。",
  "note.deductions_need_a_joint_return":
    "小费、加班费和 65 岁以上的扣除在这里是 0。已婚的人只有合报才能用，用“户主”身份也不行。",
  "note.student_loan_interest_needs_a_joint_return":
    "学生贷款利息在这里没有扣除。法律规定，已婚的人只有合报才能扣除，用“户主”身份也不行。表格说明只提到夫妻分报不能扣除，单看这句话，可以扣除 {amount}。",
  "note.unmarried_by_law_on_separate_return":
    "在某些规则下，法律把你当作未婚：最后六个月你和配偶分开住，而且孩子住的家一半以上的开支由你承担。但报税表上没有对应的选项。这个孩子由你们几个人一起供养，所以你不能用“户主”（Head of household）身份。表格说明只看你勾选的“夫妻分报”（Married filing separately），这里的数字也照这样算。按法律，即使配偶用分项扣除，你也可以有标准扣除，还可以用夫妻分报时不能用的一些扣除和抵免，比如学生贷款利息。想用其中任何一项，请先问专业报税人士。",
  "note.capital_loss_limit_while_married":
    "你已婚，又没有和配偶合报，所以卖出投资的亏损，每年最多只能抵减 $1,500 的其他收入。Schedule D 上只写了夫妻分报适用这个上限，单看这句话，你今年可以用 {amount}。没用完的部分留到下一年。",
  "note.itemized_limits_while_married":
    "你已婚，又没有和配偶合报，所以分项扣除里有两个限额只有一半：一个是州税和地方税的上限，另一个从 2026 年起适用，是房贷保险费开始减少扣除的收入线。Schedule A 的说明只写了夫妻分报适用这些限额，单看这句话，你的分项扣除最多可以到 {amount}。",
  "note.standard_deduction_while_married":
    "这里没有标准扣除，因为你的配偶用的是分项扣除。你的报税身份是“户主”，但在这条规则上，法律仍把你当作已婚而没有合报的人。表上只写了夫妻分报适用这条规则，单看这句话，标准扣除是 {amount}。",
  "note.age_amount_while_married":
    "标准扣除里因年满 65 岁或失明而增加的部分，这里用的是已婚者的较低金额，因为你的报税身份虽然是“户主”，法律在这一点上仍把你当作已婚。表格说明里的对照表给所有“户主”都用较高的金额。按那张表，标准扣除是 {amount}。",
  "note.spouse_age_as_head_of_household":
    "你的标准扣除多了一些，因为你的配偶年满 65 岁或失明，没有收入，也不是任何人的受抚养人。只要没有和配偶合报，法律就允许这样算，国税局第 501 号出版物（Publication 501）也这样写。但 Form 1040 的说明写着，用“户主”身份的人不要勾选配偶的方框。单看这句话，标准扣除是 {amount}。国税局可能会就这些方框来信询问，或去掉多出的部分。",
  "note.medicare_tax_limit_while_married":
    "额外医疗保险税（Additional Medicare Tax，Form 8959）在这里从 $125,000 的工资开始算，因为对这项税来说，法律仍把你当作已婚而没有合报的人。表上给“户主”写的是 $200,000。按那个数，税会少 {amount}。",
  "note.medicare_tax_limit_while_married_same_tax":
    "额外医疗保险税（Additional Medicare Tax，Form 8959）在这里从 $125,000 的工资开始算，因为对这项税来说，法律仍把你当作已婚而没有合报的人。表上给“户主”写的是 $200,000。按哪个数算，税都一样，所以表上不用改。",
  "note.investment_tax_limit_while_married":
    "净投资收入税（Net investment income tax，Form 8960）在这里从 $125,000 的收入开始算。表格说明写明，配偶是非税务居民的人，在这项税上按夫妻分报算。如果按说明里“户主”的 $200,000，税会少 {amount}。",
  "note.investment_tax_limit_while_married_same_tax":
    "净投资收入税（Net investment income tax，Form 8960）在这里从 $125,000 的收入开始算。表格说明写明，配偶是非税务居民的人，在这项税上按夫妻分报算。说明里给“户主”列的是 $200,000。按哪个数算，税都一样，所以表上不用改。",
  "note.investment_tax_limit_after_living_apart":
    "净投资收入税（Net investment income tax，Form 8960）在这里从 $200,000 的收入开始算，因为你和配偶分开住了六个月以上，孩子又和你同住，法律把你当作未婚。表格说明给配偶是非税务居民的人写的是 $125,000，没有提到分开住的情况。按那个数，税会多 {amount}。",
  "note.credits_need_a_tax_number":
    "子女和其他受抚养人的抵免没有算进来，因为按你的回答，{person}没有美国税号，也没有按时申请。",
  "note.not_a_dependent": "按你的回答，{person}这一年不算你的受抚养人，所以没有列进去。决定这一点的回答是：{question}。",
  "note.claim_stays_with_you":
    "你回答说{person}不能算在你这边，但这里仍然算上了{person}：{person}有半年以上和你同住，按你的回答，另一位家长和其他人都不比你优先。如果别人的报税表上也有{person}，国税局（IRS）可能会要求你们双方提供证明。",
  "note.form_2120_needed":
    "{person}由你们几个人一起供养，所以报税时要附上 Form 2120，写明其他几个人是谁。他们签过字的声明要自己留好。TaxFill 不生成这张表。{person}不能让你用“户主”（Head of household）身份。",
  "note.fbar_due": "你在美国以外的各个账户，全年最高金额加起来超过了 1 万美元。需要另外在网上提交国外账户报告 FBAR（FinCEN Form 114），网址是 bsaefiling.fincen.gov，免费。这只是申报，不是交税。截止日期是第二年的 4 月 15 日，错过的话自动延到 10 月 15 日，不用申请。每个账户要填银行名称和地址、账号，以及全年最高金额。报税表上也要写是哪个国家（Schedule B 第 7b 行）。",
  "note.form_8938_not_checked": "如果国外的资产更多，可能还要交 Form 8938。TaxFill 只能检查银行账户，而且要在这里输入所有账户和余额。具体限额见 Form 8938 的填表说明。",
  "note.foreign_tax_credit_not_claimed": "你的税表上有外国税。按你的选择，这里的数字没有用外国税收抵免。",
  "note.foreign_tax_over_the_tax_is_lost":
    "外国税中有 {amount} 超过了美国的税，不会带来退税。用这种不填 Form 1116 的简便办法时，也不能留到别的年度用。",
  "note.niit_state_tax_not_deducted":
    "净投资收入税（Net investment income tax，Form 8960）的第 9b 行可以写上一部分州税，税会稍少一点。怎样分摊由你选择，所以 TaxFill 填的是 0。",
  "note.sales_tax_not_considered":
    "州销售税可以代替州所得税来扣除。TaxFill 没有比较这两者。如果你住在没有所得税的州，可能会有差别。",
  "note.eic_spouse_was_nonresident":
    "这份报税表里有低收入工作者抵免（EIC），而你的配偶这一年至少有一段时间是非税务居民。税法和国税局 Publication 596 只看你自己的居民身份，所以 TaxFill 算上了这项抵免。但 Form 1040 说明里的步骤也问到配偶，照那样就不能用这项抵免，还要勾选第 27c 行的方框。国税局可能会问起这一点。想稳妥的话，申请之前先问专业报税人士。",
  "note.eic_child_not_listed":
    "{person}不是你的受抚养人，但仍然算进低收入工作者抵免（EIC）。这项抵免不看孩子靠谁供养，也不看孩子是不是美国公民或税务居民。{person}要填在 Schedule EIC 上，不填进受抚养人名单。",
  "note.schedule_eic_needed": "有孩子的低收入工作者抵免（EIC）还需要 Schedule EIC。TaxFill 目前还不生成这一页。",
  "note.scholarship_more_than_tuition":
    "{document_id}上，奖学金（第 5 格）比学费（第 1 格）多。用作生活费的部分可能要交税。请和你申报的内容对比。",
  "note.school_details_needed":
    "教育抵免还需要在 Form 8863 第 22 行填写学校的名称、地址和税号（EIN），Form 1098-T 上都有。",
  "note.spouse_must_itemize_too": "这里的数字用的是夫妻分报加分项扣除。这样你的配偶也必须用分项扣除，不能用标准扣除。",
  "note.student_loan_interest_not_for_a_dependent": "有人把你报成了受抚养人，所以你不能扣除学生贷款利息。",
  "note.student_loan_of_another":
    "不在你名下的学生贷款，利息没有算进来。负责还贷款的那个人也许可以扣除，就像是自己付的一样。",
  "note.espp_purchase_not_taxed":
    "通过员工购股计划（ESPP）买股票，买的时候还不用交税。请保存 Form 3922，以后卖出时会用到。",
  "note.foreign_tax_credit_not_for_nonresident": "股息在国外已交的税（第 7 格）没有算进来。非税务居民不能用这项抵免。",
  "note.roth_ira_changes_nothing":
    "存进 Roth IRA 的钱不能扣除，所以数字不变。收入高的人能存的数额会减少，甚至不能存。TaxFill 不检查这个上限。",
  "note.form_3520_due":
    "从美国以外的人那里收到的赠与或遗产在这里不用交税，但一年超过 10 万美元时，要用 Form 3520 申报。这份表要单独寄出，截止日期和报税表相同。不申报的罚款最高可达金额的 25%。",
  "note.state_refund_not_taxed": "州所得税的退税没有算进收入，因为那一年你没有用分项扣除。",
  "note.foreign_income_not_taxed_here": "你在美国以外的收入没有算进来。非税务居民的这类收入一般不用在美国交税。",
  "note.student_loan_interest_not_on_separate_return": "夫妻分报时不能扣除学生贷款利息。",
  "note.student_loan_interest_not_allowed":
    "你税表上的学生贷款利息在这里没有扣除，因为这份报税表不允许。非税务居民要有美国的工资才能扣除，已婚的人则不能扣除。",
  "note.tips_and_overtime_not_on_separate_return": "夫妻分报时不能扣除小费和加班费，所以这里是 0。",
  "note.tips_not_on_the_w2":
    "有些小费没有扣除，因为这里只算 W-2 第 12 格用代码 TP 写明的小费。如果 W-2 上漏写了，请向雇主要更正的 W-2。",
  "note.tips_on_the_w2_to_come":
    "小费可能会让税变少。能扣除多少，要看 W-2 第 12 格代码 TP 的金额。工资单上没有这个数字，所以输入 W-2 之前，估算里没有这项扣除。",
  "note.tips_occupation_not_listed":
    "{person}的 W-2 第 14b 格只有职业代码 000，表示这种工作的小费不能扣除，所以没有算进来。",
  "note.tips_by_employer_needed":
    "Schedule 1-A 的第 4 行要按雇主分别写小费。TaxFill 只知道总数，所以只填了第 5 行，第 4 行是空的，请自己填写。",
  "note.overtime_not_on_the_w2":
    "有些加班费没有扣除。从 2026 年起，只有 W-2 第 12 格用代码 TT 写明的金额才能扣除。如果 W-2 上漏写了，请向雇主要更正的 W-2。",
  "note.overtime_on_the_w2_to_come":
    "加班费可能会让税变少。能扣除多少，要看 W-2 第 12 格代码 TT 的金额。工资单上没有这个数字，所以输入 W-2 之前，估算里没有这项扣除。",
  "note.employer_number_needed":
    "{form} 还要写每个雇主的名称和税号（EIN），W-2 上都有。这几处 TaxFill 没有填：{lines}。请自己补上。",
  "note.vehicle_number_needed": "扣除车贷利息，还需要在 Schedule 1-A 的 Part IV 填写车辆识别号（VIN）。",
  "note.schedule_oi_open": "Schedule OI（Other Information，其他信息）和 Form 1040-NR 一起交，问的是你个人的情况。这几项不改变金额，在“报税表上的几个问题”里回答：{items}。空着并不等于“否”。",
  "note.form_8843_goes_with_it": "这份报税表要附上 Form 8843，说明在美国的哪些天不计入。它不影响税额。",
  "note.treaty_statement_for_w2_wages": "协定免税的这部分工资，在 W-2 上仍然算作要交税。报税表后面要附一份说明，写明协定条款和金额。TaxFill 会把它放在报税表后面。",
  "note.treaty_student_work_is_your_position":
    "这里的数字把 OPT 期间的你当作税收协定里的学生。协定和国税局的出版物都没有明确说可以这样算。这是你自己的立场，请保存能支持它的材料，国税局可能有不同看法。",
  "note.state_tax_on_exempt_wages_left_out":
    "协定免税的那部分工资所交的州税，没有算进扣除，按 W-2 第 16 格的比例分摊。怎样分摊只是对规则的一种理解，所以这是你自己的立场。",
  "note.voluntary_plan_not_deducted":
    "{document_id}的第 {box} 格有 {amount} 交给了自愿或私人的保险计划，比如加州的 VPDI 或夏威夷的 TDI。按国税局第 17 号出版物（Publication 17）第 11 章，这种钱不能扣除，所以没有算进去。",
  "note.flat_local_tax_not_deducted":
    "{document_id}的第 {box} 格有 {amount} 是在当地工作就要交的固定金额的地方税，比如宾州的 LST。它和收入多少无关，不算所得税，所以没有扣除。",
  "note.new_york_insurance_not_deducted":
    "{document_id}的第 {box} 格有 {amount} 是纽约州残疾保险或带薪家事假保险的钱。W-2 上没有写由谁承保，所以没有扣除。只有由州政府自己的保险机构 New York State Insurance Fund（NYSIF）承保时，它才确定算州税。工作场所张贴的保险通知上有承保方的名称，也可以问雇主。如果是 NYSIF，请在这里那一格的末尾加上“; NYSIF”。",
  "note.wa_cares_not_deducted":
    "{document_id}的第 {box} 格有 {amount} 是 WA Cares 的保费。国税局的出版物没有说明它算不算州税，所以没有扣除。如果要扣除，那是你自己的立场。",
  "note.treaty_rates_not_claimed":
    "你的国家的税收协定，对其中一些收入可能有更低的税率。因为没有申请协定税率，这里按 30% 计算。要不要申请，由你决定。",
  "note.payer_treated_as_us_person":
    "银行或券商寄给你的是 1099 表，这是给美国税务居民的。非税务居民应该收到 Form 1042-S。请向他们提交 Form W-8BEN 来更新。",
  "note.payer_form_fits_now":
    "银行或券商寄给你的是 1099 表，这是给美国税务居民的。你还是非税务居民的那段时间，本来应该是 Form 1042-S。按你的回答，你现在已经是税务居民，以后收到 1099 表就对得上了。如果他们问起，就填 Form W-9。",
  "note.payer_form_depends_on_status":
    "银行或券商寄给你的是 1099 表，这是给美国税务居民的，非税务居民应该收到 Form 1042-S。要给他们填哪种表，看你现在的税务身份：还是非税务居民就填 Form W-8BEN，已经是税务居民就填 Form W-9。",
  "note.interest_not_taxed": "有些利息是特意没有算进去的，非税务居民不用为它在美国交税。",
  "note.gains_not_taxed_under_183_days":
    "卖出投资的收益是特意没有算进去的。你这一年在美国不到 183 天，这种情况下非税务居民不用为它在美国交税。",
  "note.gains_not_from_us_sources":
    "卖出投资的收益是特意没有算进去的。按你的回答，你税务上的家（Tax home）在美国以外，所以这些收益不算美国收入。",
  "note.no_net_gain": "你卖出投资总的来说没有赚钱。非税务居民不能用这笔亏损抵减其他收入。",
  "note.itemized_larger_than_standard": "你的分项扣除，会比你选择的美印协定标准扣除更多。你可以比较一下两者。",
  "note.gifts_without_itemizing":
    "你捐出的钱没有用分项扣除，而是直接扣除，因为这样扣得至少一样多。这种方式最多算 1,000 美元，而且不能同时扣除州所得税。",
  "note.deductions_not_allowed_for_nonresident": "你填的支出里有几项没有扣除，因为非税务居民不能扣除它们。",
  "note.dependents_not_allowed_for_nonresident":
    "你列出的受抚养人对这份报税表没有影响。大多数非税务居民不能申报受抚养人。",
  "note.social_security_withheld_while_exempt":
    "你的工资被预扣了社会安全税和医疗保险税，而持学生类签证的非税务居民一般不用交。这笔钱不会通过这份报税表退回来，请先找雇主。“社会安全税和医疗保险税”那一栏有更多说明。",
  "note.first_year_choice_available":
    "你可能可以作“首年选择”（First-Year Choice），把这一年的最后一段时间按税务居民处理。这里的数字没有用这个选择，由你决定。",
  "note.first_year_choice_statement_needed":
    "“首年选择”（First-Year Choice）需要在报税表后附一份签名的声明。国税局第 519 号出版物（Publication 519）列出了要写的内容。",
  "note.dual_status_paper_only":
    "分成两段的年度只能寄纸质报税表：Form 1040 顶部写上“Dual-Status Return”，后面附上写有“Dual-Status Statement”的 Form 1040-NR。",
  "note.dual_status_statement_withholding":
    "请在 Form 1040 第 25d 行旁边写上“Stmt”和 {amount}。这是非税务居民那段时间预扣的税，数字来自后附的 Form 1040-NR。",
  "note.education_credit_not_open": "非税务居民不能用学费抵免，所以学费不影响这份报税表。",
  "note.fbar_not_decided": "你在美国以外的账户加起来有没有超过 $10,000，还没有确定。这不影响税额，只决定要不要另外申报国外账户（FBAR，FinCEN Form 114）。",
  "note.first_year_choice_closed":
    "因为报税表提交的方式或时间，这一年一般不能再作“首年选择”（First-Year Choice）。只有很少的例外：能拿出清楚、有说服力的证据，证明自己当时采取了合理的步骤来遵守规定。如果你可能符合，请咨询专业报税人士。",
  "note.scholarship_above_tuition":
    "{document_id}上的奖学金（第 5 格）多于学费（第 1 格），多出的部分可能要交税。非税务居民的这笔钱一般写在 Form 1042-S 上，请看看你有没有这张表。",
  "note.treaty_not_claimed": "这里按“不申请税收协定”计算。如果符合条件并申请，税通常更少。",

  // How a figure was made
  "op.copy": "从另一行抄过来",
  "op.add": "相加",
  "op.subtract": "相减",
  "op.subtract_not_below_zero": "相减，但最少是 0",
  "op.multiply": "相乘",
  "op.calculate": "根据前面各行算出",
  "op.sum_boxes": "把你的文件上各格的数字相加",
  "op.projected_from_paystub": "来自工资单：今年到现在的金额，加上剩下的发薪日",
  "op.entered": "来自你的回答",
  "op.tax_table": "查国税局的税额表（Tax Table）",
  "op.tax_schedule": "按国税局适用于较高收入的税率算出（Tax Rate Schedules）",
  "op.standard_deduction": "你的报税身份对应的标准扣除",
  "op.additional_medicare_tax": "高工资要多交的额外医疗保险税（Additional Medicare Tax）",
  "op.excess_social_security": "超过全年上限的社会安全税",
  "op.eic_table": "查国税局的低收入工作者抵免表（EIC Table）",
  "op.fixed_amount": "法律规定的固定数额",
  "op.federal_public_benefit": "抵免中只付给公民和“合格外国人”的部分",
  "op.treaty_exemption": "按你申请的税收协定不用交税的部分",
  "op.wages_less_treaty_exemption": "工资减去按协定不用交税的部分",
  "op.state_tax_on_taxed_wages": "州税，只算要交税的那部分工资",
  "op.times_rate": "乘以税率",
  "op.period_share": "分成两段的年度中，其中一段的份额",
  "op.no_standard_deduction": "0，因为分成两段的年度没有标准扣除额",
  "op.count": "人数或件数，不是金额",
  "op.smaller_of": "取较小的数",
  "op.larger_of": "取较大的数",
  "op.capital_gain_worksheet":
    "按长期收益和合格股息的较低税率算出（Qualified Dividends and Capital Gain Tax Worksheet）",
  "op.share_cost": "买股票付的钱，加上当作工资计税的部分",
  "op.share_cost_adjustment": "把券商写的成本改成调整后的成本，并去掉现在不能算的亏损",
  "op.share_pay": "哪张 W-2 上都没有的股票收入",
  "op.share_part": "一笔卖出中写在这一行的部分",
  "op.capital_loss_limit": "亏损，最多到一年允许的数额",
  "op.itemized_deductions": "分项扣除，已经考虑上限",
  "op.mortgage_insurance_phaseout": "房贷保险费，收入越高能扣的越少",
  "op.gifts_floor": "捐款，先减去收入的 0.5%",
  "op.net_investment_income_tax": "净投资收入税（Net investment income tax），较高收入的人为投资收入多交的税",
  "op.student_loan_phaseout": "学生贷款利息，收入越高能扣的越少",
  "op.credit_phaseout": "抵免，收入越高能用的越少",
  "op.care_credit_rate": "按你的收入对应的照护抵免比例",
  "op.credit_limit": "抵免，最多到它能减少的税额",
  "op.not_due": "不适用于你，所以是 0",
  "op.not_taxed": "非税务居民的报税表上，这一行不写这种收入",
  "op.other": "其他步骤",
  "op.as_filed": "照抄你提交的报税表",
  "op.state_tax_limit_reduced": "州税和地方税的扣除上限，因为收入高而降低",
  "problem.cannot_be_divided": "“{question}”是两个人一起回答的。不合报的数字需要分开的金额，而 TaxFill 不会替你们拆分。",
  "problem.foreign_tax_on_pay_not_covered":
    "在国外工作的工资被别的国家收了税（{person}）。这要用 Form 1116 或 Form 2555 来减免，TaxFill 不计算，所以这份报税表没有数字。税收协定对这笔工资有没有帮助，TaxFill 也不检查。",
  "problem.other_foreign_income_not_covered": "有来自美国以外的收入，TaxFill 在这份报税表上不计算（{person}）。",
  "problem.treaty_residence_abroad_not_covered": "你们当中有人按税收协定主张自己是别国居民。选了合报，两个人都不能这样主张，两者不能同时成立。协定的其他条款还能不能用，TaxFill 不检查。",
  "problem.joint_choice_after_death_not_covered":
    "你的配偶已经去世，而这里需要选择合报。如果以前作的选择当时仍然有效，去世的那一年还照样有效。代表配偶处理事务的人要替配偶签字。这两种情况 TaxFill 都不计算，请咨询专业报税人士。",
  "problem.investment_tax_of_each_not_covered":
    "在这份报税表上，净投资收入税（Net investment income tax）要两个人各算各的。按你们的金额需要交这项税（{people}），而 TaxFill 不计算这种情况。",
  "problem.neither_way_covered": "无论选不选合报，TaxFill 在这里都算不出完整的报税表，两种情况的原因不同。这不等于你们不能报税，可以请专业报税人士帮忙。",
  "problem.investment_tax_apart_not_covered":
    "按你的回答，净投资收入税（Net investment income tax）上的第二项选择仍然有效。这样，即使各报各的，这项税也把你当作美国税务居民。TaxFill 不计算这种情况。",
  "note.joint_return_not_before": "作了“首年选择”（First-Year Choice）的报税表，最早要到{day}才能寄出，前提是到那时为止一直待在美国。",
  "note.joint_return_not_before.open": "作了“首年选择”（First-Year Choice）的报税表，要等第二年的天数达到要求以后才能寄出。具体哪天还不知道。",
  "note.joint_return_not_open": "这里不能合报。{reasons}",
  "note.joint_return_not_open.declined": "你们当中至少有一个人不选择合报，所以这里的数字是分开报税的结果。",
  "note.joint_choice_name_not_settled":
    "Form 1040 上那个方框旁边，这里写的名字是：{names}。如果一位仍是非税务居民，另一位在这一年里成了税务居民，Form 1040 的填表说明和国税局第 519 号出版物对写谁的名字讲得不一样。写哪一个都不影响税额。",
  "note.foreign_pay_exclusion_not_checked": "在国外工作的工资，这里全部算进来。在国外住得够久、又在那里工作的人，有时可以用 Form 2555 免掉一部分。TaxFill 不检查这一点。",
  "note.spouse_treaty_not_checked": "你的配偶这一年有学生或交流访问的身份。合报时，税收协定也可能免掉其中一部分工资的税。TaxFill 只计算你自己的协定待遇，不计算配偶的。",
  "note.fbar_without_accounts_of": "填报 FBAR（FinCEN Form 114）时，只属于{person}的国外账户在这里不算。这份报告适用于美国公民，以及按一般标准算税务居民的人，而这项选择不会让人在这方面成为居民。",
  "note.investment_tax_each_alone": "合报的选择管不到净投资收入税（Net investment income tax，Form 8960）。这项税两个人各算各的，这里的表格是给其中一位的：{person}。",
  "note.investment_tax_form_of_each": "不用交净投资收入税（Net investment income tax）。但按收入，报税表仍要附上 Form 8960（{people}），而 TaxFill 不填这种情况的表。",
  "note.investment_tax_election_made": "在净投资收入税（Net investment income tax）上，你们也选择了两个人合在一起、都按税务居民处理。这项选择写在 Form 8960 上。",
  "note.investment_tax_election_goes_on": "在净投资收入税（Net investment income tax）上，你们也选择了两个人合在一起、都按税务居民处理。这项选择写在 Form 8960 上，以后的年度继续有效。",
  "note.investment_tax_election_too_late":
    "这里没有提供第二项选择，也就是在净投资收入税（Net investment income tax）上两个人合在一起算。按规定，它只能在是美国公民或税务居民的那一位第一次需要交这项税的年度作，而按你的回答，那是更早的一年。",
  "note.earlier_choice_not_answered": "只有以前没有作过会妨碍这次的同类选择，这些数字才成立。你们当中有没有人作过，这里还不知道。",
  "note.joint_accounts_halved": "文件上写着两个人名字的，每笔金额一人一半。",
  "note.dependents_with_the_taxpayer": "你们的受抚养人，这里都算在你的报税表上，不在配偶那份上。",
  "note.foreign_pay_taken_as_before_the_move": "在国外工作的工资，这里当作成为税务居民之前的收入，所以没有算进来（{person}）。",
  "note.extension_payment_left_out": "申请延期时付的 {amount}，这里没有算进来，因为没有写明是替谁付的。",
  "note.choice_can_be_ended_until": "你们任何一个人都可以在{date}之前（含当天）结束今年的这项选择。这个日期来自国税局第 519 号出版物；法规写的是延期之后的截止日期，也就是{extended}。结束以后，两个人都不能再作。",
  "note.first_year_choice_after_the_time":
    "“首年选择”（First-Year Choice）一般只有随报税表按时寄出才有效，算上延期，最晚是{date}。按你们的天数和今天的日期，已经赶不上了。用这一栏之前，请先咨询专业报税人士。",
  "note.joint_return_safe_day_over":
    "你已经提交过分开报税的报税表。改成夫妻合报，稳妥的最后日期是{day}，这一天已经过了。有两种情况可能还可以晚一点：这一天是周末或节假日，或者你当时是非税务居民，而且没有需要预扣美国所得税的工资。对改成合报，官方没有这样说明，所以不要自己认定还来得及，请先咨询专业报税人士。",
  "note.joint_return_can_be_changed_until":
    "你们已经选择了合报。一般来说，只有在截止日期{date}之前（含当天）才能改成分开报税。如果当时有更多时间（申请过延期，或者住在国外），期限是{extended}。要按这个较晚的日期来办，请先咨询专业报税人士。",
  "note.joint_return_can_be_changed_until.date": "你们已经选择了合报。一般来说，只有在截止日期{date}之前（含当天）才能改成分开报税。",
  "note.foreign_accounts_left_out": "关于国外账户的问题，这里没有写（{person}）。这不影响税额。",
  "note.foreign_accounts_not_divided": "关于国外账户，你是替两个人一起回答的，这里两份报税表都用同一个回答。这不影响税额。",
  "op.own_share": "属于其中一位的部分",

  // Interest from banks abroad
  "problem.foreign_interest_not_entered": "按你的回答，还有国外的利息没有在这里填。请在文件页面添加，每个账户填一份。",
  "problem.long_deposit_not_entered": "按你的回答，还有一笔存期超过一年、到期才付息的存款没有填。它的利息每年都要算一部分。请在文件页面添加“国外长期定期存款”。",
  "problem.deposit_interest_needed": "{document_id}：请填这笔存款到期时付的利息。虽然银行还没有付，其中一部分也算今年的。存单上会写利息金额或年利率。",
  "problem.deposit_money_not_entered": "{document_id}：按你的回答，这笔存款到期后，{foreign} {currency} 进了国外的账户或一年以内的存款。这里填的账户都没有过这么多钱。请在文件页面补填那个账户，或者改高它的最高余额：钱进来的那一天，就在那个账户里。",
  "problem.deposit_money_not_entered.long_deposit": "{document_id}：按你的回答，这笔存款到期后，{foreign} {currency} 转成了国外另一笔长期存款。这里填的存款里，没有一笔是从到期那天起、在这一年里开始的。请在文件页面补填。如果新的存款到第二年才开始，在那之前钱就在账户里，请改选进了账户的那个回答。",
  "problem.deposit_interest_counted_twice": "{document_id}：按你的回答，这个账户的利息里包括了一笔已经单独填了一份的存款的利息。请把那笔利息从这一份里去掉；银行从那笔利息里预扣的税也要去掉。",
  "problem.deposit_counted_twice.ended": "{document_id}：按你的回答，12 月 31 日的余额里有一笔存款的钱，那笔存款正好在这一天到期，而且已经单独填了一份。请把这笔钱从 12 月 31 日的余额里去掉。最高余额不用改。",
  "problem.deposit_counted_twice.both": "{document_id}：按你的回答，这个账户的余额里包括了已经单独填了一份的存款。如果是还没到期的，请从两个余额里都去掉。如果正好在 12 月 31 日到期，只从 12 月 31 日的余额里去掉。",
  "problem.deposit_counted_twice": "{document_id}：按你的回答，这个账户的余额里包括了一笔还没到期、已经单独填了一份的存款。请把那笔存款从余额里去掉。",
  "problem.year_end_balance_needed": "{document_id}：请填 12 月 31 日的余额。报税表要不要附上 Form 8938，要看这一天的金额。所有国外账户合计的限额是 {limit}。",
  "problem.foreign_entry_names_a_fund": "{document_id}：名称里有“{word}”，看起来是基金或理财产品，不是银行存款。这类产品在美国税法上另有规定，常常要填 Form 8621，TaxFill 不计算。如果它是普通存款，请只填银行名称。",
  "problem.interest_credits_differ": "{document_id}：你填的各次利息加起来，和这份文件上的利息不一样，或者有一次不在这一年。请对照银行的明细核对。",
  "problem.deposit_before_residency_not_covered": "{document_id}：这笔长期存款在你成为美国税务居民之前就开始了。这种情况下有多少利息要交税，没有官方文件说清楚，所以 TaxFill 不给出数字。请咨询专业报税人士。",
  "problem.deposit_ended_early_not_covered": "{document_id}：长期存款提前支取，利息就和原来说的不同，TaxFill 不计算这种情况下每年的部分。请咨询专业报税人士。",
  "problem.deposit_of_another_year": "{document_id}：这笔存款的存期不包括报税的这一年。请核对起息日和到期日，或者删除这份文件。",
  "problem.deposit_parts_not_declared": "{document_id}：这笔利息有一部分本来应该写在以前年度的报税表上。怎样补正要由专业报税人士判断，而且要先于这份报税表处理。",
  "problem.recurring_deposit_not_covered": "每月存一笔的存款，每一笔都相当于一笔单独的小存款。总存期超过一年时，TaxFill 不计算。请咨询专业报税人士。",
  "note.foreign_interest_counted": "{document_id}（{country}）的利息是 {dollars}：{foreign} {currency}，除以{average}。美国税务居民要申报全世界的利息，金额很少也要报，当地免税也要报。",
  "note.foreign_interest_counted.dollars": "{document_id}（{country}）的利息是 {dollars}。美国税务居民要申报全世界的利息，金额很少也要报，当地免税也要报。",
  "rate.irs": "国税局公布的全年平均汇率 {rate}",
  "rate.treasury": "财政部四个季度汇率的平均数 {rate}（国税局没有公布这种货币的汇率）",
  "rate.so_far": "财政部目前已公布汇率的平均数 {rate}",
  "rate.filed": "你的报税表看来用的汇率（大约 {rate}）",
  "bank.deposit": "{bank}，{day}到期的存款",
  "note.deposit_taxed_at_the_end": "{document_id}：和存期相比，这笔存款的利息很少。这时美国税法不要求分摊到各年，全部利息都算在 {year} 年。",
  "note.deposit_taxed_at_the_end.short": "{document_id}：这笔存款的存期不超过一年。利息在银行付息的 {year} 年一次算清，在那之前不算。",
  "note.deposit_may_count_twice": "同一家银行的账户和存款都在这里填了。如果账户的余额里已经包括了那笔存款，申报国外账户时就会算两次。还没回答的问题：{questions}。",
  "note.long_deposit_part": "{document_id}（{country}）：存期超过一年，到期才付息，按你填的内容，年利率是 {percent}%。美国税法要求每年申报一部分利息。今年的部分是 {foreign} {currency}，按{average} 折合 {dollars}，虽然银行还没有付。其余的 {foreign_left} {currency} 算在以后的年度，请保存这一页。",
  "note.long_deposit_part.last": "{document_id}（{country}）：今年到期，按你填的内容，年利率是 {percent}%。以前各年已经分到了一部分利息，留给今年的是 {foreign} {currency}，按{average} 折合 {dollars}。",
  "note.long_deposit_part.dollars": "{document_id}（{country}）：存期超过一年，到期才付息，按你填的内容，年利率是 {percent}%。美国税法要求每年申报一部分利息。今年的部分是 {dollars}，虽然银行还没有付。其余的 ${foreign_left} 算在以后的年度，请保存这一页。",
  "note.foreign_interest_in_two_parts": "{document_id}：你从 {since} 起是税务居民。从这一天起入账的利息要算：{counted}。之前入账的不算：{not_counted}。金额的货币是 {currency}。",
  "note.foreign_interest_in_two_parts.none": "{document_id}：你从 {since} 起是税务居民。利息都是在这之前入账的，所以都不用在这里交税：{not_counted}。金额的货币是 {currency}。",
  "note.foreign_interest_in_two_parts.all": "{document_id}：你从 {since} 起是税务居民。利息都是从这一天起入账的，全部要算：{counted}。金额的货币是 {currency}。",
  "note.foreign_bank_tax_not_credited": "{document_id}：银行扣下了约 {taken_off} 的税，这份报税表没有用它来抵税。在这里，抵免外国税需要 Form 1116，TaxFill 不填这张表。最多约 {at_most} 可能抵免，因为税收协定把这种税限制在 {percent}%。十年之内，你可以用 Form 1040-X 补申请抵免。其余部分只能向对方国家申请退回。",
  "note.foreign_bank_tax_not_credited.no_limit": "{document_id}：银行扣下了约 {taken_off} 的税，这份报税表没有用它来抵税。在这里，抵免外国税需要 Form 1116，TaxFill 不填这张表。税收协定可能会限制能抵免的金额。十年之内，你可以用 Form 1040-X 补申请抵免。",
  "note.foreign_tax_credit_needs_form_1116": "你的 1099 表上有 {amount} 的外国税，这里没有抵免：因为你还有国外银行的利息，抵免需要 Form 1116，TaxFill 不填这张表。十年之内，你可以用 Form 1040-X 补申请。",
  "note.foreign_interest_not_taxed_here": "非税务居民不用为国外银行的利息在美国交税，也不用填在任何地方，这一年也不用提交 FBAR（FinCEN Form 114）。",
  "note.foreign_accounts_may_be_missing": "还不能确定你所有的国外账户和最高余额都填在这里了。税额是按已经填的内容算的。为了判断要不要另外申报国外账户，请回答：{questions}。",
  "note.foreign_accounts_not_entered": "按你的回答，还有国外账户没有在这里填，而且它们没有利息。判断要不要申报国外账户时，这些账户也要算。",
  "note.foreign_money_of_others": "如果你名下的账户里有一部分是别人的钱，比如父母的，或者分开报税时配偶的，这里仍然把利息全部算作你的。这样比较稳妥。利息到底算谁的，要看当地法律。如果想少报，请咨询专业报税人士。申报国外账户时，都按整个账户的金额算。",
  "note.foreign_interest_stays_low": "你的国外账户最多有过 {highest}，填的利息是 {interest}，按你的回答没有漏。如果以后发现还有长期存款或基金，这里的数字会变。",
  "note.foreign_interest_stays_low.beside_deposits": "不算单独填了一份的存款，你的国外账户最多有过 {highest}，填的利息是 {interest}，按你的回答没有漏。如果以后发现还有别的存款或基金，这里的数字会变。",
  "note.foreign_interest_looks_low": "和国外账户里的钱相比，填的利息很少，或者有账户填了 0。请再查一下：有没有一年以上的定期存款、自动转存的存款，或者理财、基金？如果漏了，这里算出的税就偏低。还没回答的问题：{questions}。",
  "note.foreign_interest_looks_high": "有一份国外银行的利息超过了它最高余额的十分之一。请对照银行的明细，核对这两个金额。还没回答的问题：{questions}。",
  "note.foreign_money_changed": "如果你把超过大约 5,000 美元的外币换成了美元，而这种货币在你得到之后升值了，汇兑收益可能要交税（单次超过 200 美元时）。TaxFill 不计算这一项。",
  "note.foreign_rates_provisional": "{year} 年的平均汇率还没有公布。国外的利息先按财政部目前已公布汇率的平均数折算，余额按其中最近的一个折算。数字以后还可能有小的变化。",
  "note.fbar_accounts": "{person}的 FBAR（FinCEN Form 114）要用到每个账户全年的最高金额，合计 {total}：{accounts}。账号和银行地址请看自己的资料。",
  "note.fbar_accounts.deposits": "{person}的 FBAR（FinCEN Form 114）要用到每个账户全年的最高金额，合计 {total}：{accounts}。同一笔钱从一个账户转到另一个账户，也要在两个账户里各算一次，所以这个合计可能比你实际有过的钱多。账号和银行地址请看自己的资料。",
  "note.fbar_of_a_child": "孩子名下的国外账户算孩子的，不算在这里。如果孩子的账户合计超过 1 万美元，孩子要单独提交一份 FBAR（FinCEN Form 114）。孩子太小时，由父母代为提交。",
  "note.fbar_not_due": "按你填的余额，你的国外账户合计最多是 {total}，没有超过 1 万美元，所以不用提交 FBAR（FinCEN Form 114）。但因为有国外账户，报税表还是要附上 Schedule B。",
  "note.fbar_not_due.provisional": "按你填的余额和目前最新的汇率，你的国外账户合计最多是 {total}，没有超过 1 万美元。但要不要提交 FBAR（FinCEN Form 114），最后要看财政部 12 月 31 日的汇率。汇率公布后请再看一次。因为有国外账户，报税表都要附上 Schedule B。",
  "note.form_8938_due": "你的国外账户在 12 月 31 日合计 {year_end}，全年任何一天都不超过 {highest}。住在美国的人，12 月 31 日的限额是 {limit_year_end}，任何一天的限额是 {limit_any_day}。所以报税表要附上 Form 8938。TaxFill 不生成这张表，少了它，报税表就不齐全。FBAR 是另一份申报，也要提交。你只有签字权的账户，FBAR 要算，Form 8938 不算。",
  "note.form_8938_due.open": "全年至少有一天，你的国外账户合计超过了 {limit_any_day}，这是住在美国的人的限额。所以报税表要附上 Form 8938。TaxFill 不生成这张表，少了它，报税表就不齐全。FBAR 是另一份申报，也要提交。你只有签字权的账户，FBAR 要算，Form 8938 不算。",
  "note.form_8938_due.at_least": "你的国外账户在 12 月 31 日合计至少有 {year_end}（有的账户还没有填这一天的余额），超过了住在美国的人的限额 {limit_year_end}。所以报税表要附上 Form 8938。TaxFill 不生成这张表，少了它，报税表就不齐全。FBAR 是另一份申报，也要提交。你只有签字权的账户，FBAR 要算，Form 8938 不算。",
  "note.form_8938_under_limits": "你填的银行账户合计最多 {highest}。住在美国的人，12 月 31 日超过 {limit_year_end}，或者任何一天超过 {limit_any_day}，才需要 Form 8938。在国外持有的股票、基金和保险也要算进去。",
  "note.form_8938_under_limits.by_answer": "你填的各个最高余额加起来是 {highest}，但按你的回答，没有哪一天合计超过 {limit_any_day}。住在美国的人，任何一天超过这个数，或者 12 月 31 日超过 {limit_year_end}，才需要 Form 8938。在国外持有的股票、基金和保险也要算进去。",
  "note.form_8938_under_limits.by_answer_provisional": "按目前最新的汇率，你填的各个最高余额加起来是 {highest}，但按你的回答，没有哪一天合计超过 {limit_any_day}。住在美国的人，任何一天超过这个数，或者 12 月 31 日超过 {limit_year_end}，才需要 Form 8938。最后要看 12 月 31 日的余额和汇率。在国外持有的股票、基金和保险也要算进去。",
  "note.form_8938_under_limits.provisional": "按目前最新的汇率，你填的银行账户合计最多 {highest}。住在美国的人，12 月 31 日超过 {limit_year_end}，或者任何一天超过 {limit_any_day}，才需要 Form 8938。最后要看 12 月 31 日的余额和汇率。在国外持有的股票、基金和保险也要算进去。",
  "note.form_8938_year_end_missing": "可能需要 Form 8938，要看你的国外账户在 12 月 31 日有多少钱。这一天的限额是 {limit_year_end}。请补填这一天的余额：{documents}。",
  "note.schedule_b_added_with_cents": "Schedule B 各行加起来是 {listed}，第 2 行是 {total}。每一行是各自四舍五入的；第 2 行是连同美分相加，最后只舍入一次。",
  "op.add_with_cents": "连同美分相加，再四舍五入",
};
