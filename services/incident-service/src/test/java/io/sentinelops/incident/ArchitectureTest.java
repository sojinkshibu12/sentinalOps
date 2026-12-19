package io.sentinelops.incident;

import com.tngtech.archunit.core.importer.ClassFileImporter;
import com.tngtech.archunit.core.importer.ImportOption;
import org.junit.jupiter.api.Test;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.classes;

class ArchitectureTest {
    @Test
    void dependenciesPointInward() {
        var production = new ClassFileImporter()
                .withImportOption(new ImportOption.DoNotIncludeTests())
                .importPackages("io.sentinelops.incident");

        classes().that().resideInAnyPackage("..domain..", "..exception..")
                .should().onlyDependOnClassesThat().resideInAnyPackage("java..", "..domain..", "..exception..")
                .check(production);

        classes().that().resideInAnyPackage("..application..", "..repository..")
                .should().onlyDependOnClassesThat().resideInAnyPackage(
                        "java..", "..domain..", "..exception..", "..application..", "..repository..")
                .check(production);

        classes().that().resideInAPackage("..controller..")
                .should().onlyDependOnClassesThat().resideInAnyPackage(
                        "java..", "..controller..", "..application..", "..dto..", "..domain..", "org.springframework.web..", "org.springframework.http..", "org.springframework.security..", "jakarta.validation..", "..exception..")
                .check(production);
    }
}
