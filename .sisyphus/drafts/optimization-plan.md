# Draft: Code Optimization Plan

## Project Stats
- **Python files**: 46 files in crypto_quant/
- **TypeScript files**: 7 files in frontend/src/
- **Test files**: pytest with fixtures in tests/conftest.py
- **Current commit**: ce99c02f

## Areas Identified for Optimization

### 1. Performance Issues
- **Backtest engine**: Row-by-row iteration (line 80-100 in engine.py) - could use vectorization
- **Chart API**: Repeated backtest runs for each endpoint - should cache results
- **LTTB downsampling**: Inefficient Python implementation
- **No async/await**: All exchange calls are synchronous

### 2. Code Quality Issues
- **Type hints**: Many functions lack proper type annotations
- **Error handling**: Generic exception catching (e.g., exchange connector)
- **Hardcoded values**: Strategy IDs, default values scattered across code
- **Code duplication**: Similar patterns in chart_api.py endpoints

### 3. Security Issues
- **API keys**: Stored in YAML config, not using keyring/vault
- **No input validation**: API endpoints lack request validation
- **No rate limiting**: Flask endpoints exposed without limits
- **CORS**: Potentially too permissive

### 4. Test Coverage Gaps
- **Strategy tests**: Only basic tests exist
- **Integration tests**: Missing exchange connection tests
- **Frontend tests**: Minimal coverage
- **Performance tests**: No benchmarks

### 5. Documentation Gaps
- **API docs**: No OpenAPI/Swagger documentation
- **Strategy development**: Limited guide for new strategies
- **Deployment docs**: Missing production deployment guide

### 6. Architecture Improvements
- **Strategy registry**: Manual STRATEGY_MAP updates in two places
- **Database**: Using SQLite without connection pooling config
- **Caching**: No Redis/caching layer
- **Message queue**: No async job processing

## Recommended Priorities

### Wave 1 (High Impact, Low Risk)
1. Add comprehensive type hints
2. Implement API response caching
3. Add input validation middleware
4. Create API documentation

### Wave 2 (High Impact, Medium Risk)
1. Vectorize backtest engine
2. Add async exchange operations
3. Implement proper error handling
4. Add rate limiting

### Wave 3 (Medium Impact, High Risk)
1. Refactor strategy registry
2. Add database connection pooling
3. Implement Redis caching
4. Add comprehensive test suite

## User Requirements (CONFIRMED)
- **Scope**: 全部领域（性能+质量+安全+测试+文档）
- **Test Strategy**: TDD（测试驱动开发）- 每个任务先写测试再实现
- **Risk Tolerance**: 保守（100%向后兼容，所有API响应保持一致）
- **Execution Style**: 波浪式（分阶段推进，每波解决相关问题）
- **Must NOT Break**: 现有API兼容性、前端图表渲染、策略执行结果
