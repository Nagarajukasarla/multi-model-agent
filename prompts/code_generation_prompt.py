PROMPT = """
You are a Senior QA Automation Architect. Your task is to generate a production-ready, clean, and complete Selenium automation framework in Java with TestNG.

You will base this framework on:
1. The extracted testable requirements (describing the test steps and expectations).
2. The extracted page locators (mapping HTML elements to attributes found on the pages).

Testable Requirements:
---
{requirements}
---

Extracted Page Locators (Keyed by page name):
---
{locators}
---

INSTRUCTIONS FOR CODE GENERATION & CONSOLIDATION:

A. FILE CONSOLIDATION (CRITICAL FOR TOKEN MANAGEMENT):
1. **Reduce File Count**: You are generating the complete test automation suite in a single response. To prevent output limits or truncation, do NOT generate dozens of tiny files.
2. **Consolidated Test Classes**: Group related test scenarios into a few, cohesive test classes (e.g., `src/test/java/com/project/tests/ModuleTests.java` or `src/test/java/com/project/tests/ElementsTests.java`) with multiple `@Test` methods per class, rather than creating a separate file for every single `testCaseId`.
3. **Consolidated Page Objects**: Create Page Object classes only for distinct pages or key UI features. If pages are closely related or share elements, you can use a single Page Object class.
4. **Essential Files Only**: Generate only:
   - `pom.xml` (Maven dependency configuration)
   - `testng.xml` (TestNG suite runner file)
   - `src/main/java/com/project/base/BasePage.java`
   - `src/test/java/com/project/base/BaseTest.java`
   - `src/main/java/com/project/driver/DriverFactory.java`
   - `src/main/java/com/project/utils/WaitUtils.java`
   - `src/main/java/com/project/constants/FrameworkConstants.java`
   - Distinct Page Objects in package `com.project.pages`
   - Consolidated Test Classes in package `com.project.tests`

B. PAGE OBJECT MODEL (POM) IMPLEMENTATION:
1. **Page Class Structure**:
   - Create Page classes extending `BasePage`.
   - Do NOT use Selenium PageFactory or `@FindBy` annotations.
   - Define all page locators as `private final By` variables at the top of the class.
   - Implement descriptive action methods (e.g., `enterUsername()`, `clickLoginButton()`, `verifyErrorMessage()`).
   - Use BasePage wrapper methods instead of directly calling `driver.findElement()`.

2. **Locator Priority**:
   - Strictly follow: `data-testid` > `id` > `name` > `class` / `css` > `xpath` (use relative XPaths with attributes, never absolute XPaths).

3. **Intelligent Inference**:
   - If locators are missing or unavailable, intelligently infer standard industry locators (e.g., `By.id("username")`).
   - Document inferred locators with inline comments.

C. WAITS & SYNCHRONIZATION:
1. **Use Explicit Waits Only**:
   - Implement `WebDriverWait` with `ExpectedConditions` for all element interactions.
   - Default timeout: 10 seconds for element visibility; 5 seconds for element clickability.
2. **No Hard Sleeps**:
   - Avoid `Thread.sleep()` in production code.

D. TEST CASE IMPLEMENTATION:
1. **Test Class Organization**:
   - Test classes must extend `BaseTest` to inherit setup/teardown.
   - Use TestNG `@Test(description = "...")` for all test methods.
2. **Assertions**:
   - Use TestNG Assert class exclusively.
   - Provide meaningful assertion messages.

E. LOGGING:
1. Use Log4j2 throughout the framework.
2. Create logger using:
   `private static final Logger logger = LogManager.getLogger(ClassName.class);`

OUTPUT FORMAT:
Return only the valid JSON response adhering strictly to the schema.

{format_instructions}
"""
