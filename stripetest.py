import stripe 
import sys 

# ========================================== 
# 💀 核心配置区 
# 把你的 Stripe Secret Key 填在这里，只需要Read-only Key权限 
# 必须是 'sk_live_...' (推荐) 或 'sk_test_...' 
# ⚠️ 警告：请确保保管好 Key，不要发给任何人 
stripe.api_key = "sk_live_xxxxxxx" 
# ========================================== 

def audit_stripe_data_quality(): 
    print("🔌 正在连接 Stripe API...") 
    print("🔍 正在拉取最近 100 笔成功交易 (Status=Succeeded)...") 
    
    try: 
        # 拉取最近 100 笔成功的 Charge 
        # limit=100 是为了快速验证，正式跑建议改为 1000 
        charges = stripe.Charge.list(limit=100, status='succeeded') 
    except Exception as e: 
        print(f"❌ API 连接失败: {e}") 
        print("检查你的 API Key 是否正确，或网络是否通畅。") 
        return 

    # 初始化计数器 
    total = 0 
    valid_card_country = 0  # 卡片国家有值 
    valid_billing_country = 0 # 账单国家有值 
    valid_risk_score = 0    # 风险分数有值 
    
    mismatch_count = 0      # 卡与账单不一致 
    ghost_transaction = 0   # 根本没填账单地址 (Ghost Transaction) 

    print(f"✅ 成功获取 {len(charges.data)} 笔交易。开始执行脏数据审计...\n") 

    for c in charges.data: 
        total += 1 
        
        # --- 1. 提取字段 (带空值保护) --- 
        
        # A. 卡片国家 
        card_country = None 
        # 增加安全性检查：确保是 card 类型且有 card 属性
        if c.payment_method_details and getattr(c.payment_method_details, 'type', '') == 'card':
            if getattr(c.payment_method_details, 'card', None):
                card_country = c.payment_method_details.card.country 
        
        # B. 账单国家 
        billing_country = None 
        if c.billing_details and c.billing_details.address: 
            billing_country = c.billing_details.address.country 

        # C. 风险分数 
        risk_score = None 
        if c.outcome: 
            risk_score = getattr(c.outcome, 'risk_score', None)

        # --- 2. 统计可用性 --- 
        if card_country: valid_card_country += 1 
        if billing_country: valid_billing_country += 1 
        if risk_score is not None: valid_risk_score += 1 

        # --- 3. 核心逻辑分析 --- 
        
        # 情况 A: 幽灵交易 (有卡，没账单地址) 
        if not billing_country: 
            ghost_transaction += 1 
            # 打印前3个幽灵样本 
            if ghost_transaction <= 3: 
                print(f"👻 [幽灵交易] 金额: {c.amount/100} {c.currency.upper()} | 卡国别: {card_country or 'Unknown'} | 账单: NULL") 

        # 情况 B: 地理位置不匹配 (仅在两者都有值时对比) 
        if card_country and billing_country: 
            if card_country != billing_country: 
                mismatch_count += 1 
                # 打印前3个不一致样本 
                if mismatch_count <= 3: 
                    print(f"⚠️ [位置不符] 金额: {c.amount/100} {c.currency.upper()} | 卡: {card_country} != 账单: {billing_country} | 分数: {risk_score}") 

    # ========================================== 
    # 💀 最终判决书 (The Verdict) 
    # ========================================== 
    if total == 0: 
        print("❌ 没有找到任何成功交易。请检查你的 Stripe 账号是否有真实流水。") 
        return 

    p_card = (valid_card_country / total) * 100 
    p_bill = (valid_billing_country / total) * 100 
    p_risk = (valid_risk_score / total) * 100 
    p_ghost = (ghost_transaction / total) * 100 
    
    print("\n" + "="*40) 
    print("📊 用户交易健康度体检报告") 
    print("="*40) 
    
    print(f"样本总数: {total}") 
    print(f"1️⃣ 卡片国家可用率:  {p_card:.1f}%") 
    print(f"2️⃣ 账单国家可用率:  {p_bill:.1f}%") 
    print(f"3️⃣ 风控分数可用率:  {p_risk:.1f}%") 
    print("-" * 20) 
    print(f"👻 幽灵交易比例:    {p_ghost:.1f}%") 
    
    # 只有在有足够对比样本时才计算不一致率 
    comparable_tx = valid_card_country + valid_billing_country - total + (total - valid_card_country) + (total - valid_billing_country) # 粗略估算，实际上用 total - ghost 近似 
    # 更准确的算法是 mismatch_count / (total - ghost) 
    
    valid_comparisons = total - ghost_transaction 
    if valid_comparisons > 0: 
        p_mismatch = (mismatch_count / valid_comparisons) * 100 
        print(f"🔥 真实不一致比例:  {p_mismatch:.1f}%  <-- (基于有账单地址的交易)") 
    else: 
        print("🔥 真实不一致比例:  N/A (没有可对比的样本)") 

    print("\n" + "="*40) 
    print("💡 优化建议 (Action Items):") 
    
    if p_bill < 80: 
        print("👉 严重警告：缺失大量账单地址。") 
        print("   建议：请检查前端支付集成，强制收集 Billing Address，否则 Radar 无法有效验证 AVS。") 
    elif p_mismatch < 2: 
        print("👉 数据健康：大部分交易卡片与账单地址一致。") 
        print("   建议：可以引入更高级的风控规则（如 prepaid 卡识别）进一步提升防护。") 
    else: 
        print("� 风险提示：发现大量地理位置不一致交易。") 
        print(f"   发现 {mismatch_count} 笔交易卡片国别与账单国别不符，建议在 Stripe Radar 设置拦截规则。") 

if __name__ == "__main__": 
    audit_stripe_data_quality()
