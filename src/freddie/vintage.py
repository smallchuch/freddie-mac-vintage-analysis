"""Stage 02: cumulative and marginal default/prepay rates by vintage x MOB, fixed-MOB table."""



def cumulative_rate(loan_table, event):
    # 1. denominator: loans per vintage (ALL loans)
    # 2. max observed MOB per vintage (from last_mob)
    # 3. numerator: filter first_event == event, groupby vintage + event_mob, size
    # 4. unstack vintage to columns (fill 0), reindex MOB 0..max (fill 0)
    # 5. mask beyond each vintage's max MOB (your numpy broadcast)
    # 6. cumsum, then div by the denominator (axis=1)
    return rates