package com.encircle360.oss.bankbote.statements;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Properties;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.config.YamlPropertiesFactoryBean;
import org.springframework.boot.logging.LogLevel;
import org.springframework.core.io.ClassPathResource;

/**
 * PDFBox and FontBox log names taken from a document and long stack traces; the default
 * configuration switches them off, as a text that Spring Boot reads as the level OFF.
 */
class PdfBoxLoggingTest {

  @Test
  void theDefaultConfigurationSwitchesTheLogOfPdfBoxOff() {
    YamlPropertiesFactoryBean yaml = new YamlPropertiesFactoryBean();
    yaml.setResources(new ClassPathResource("application.yaml"));
    Properties properties = yaml.getObject();

    for (String logger : new String[] {"org.apache.pdfbox", "org.apache.fontbox"}) {
      String level = properties.getProperty("logging.level." + logger);
      assertThat(level).isEqualTo("off");
      assertThat(LogLevel.valueOf(level.toUpperCase(java.util.Locale.ROOT)))
          .isEqualTo(LogLevel.OFF);
    }
  }
}
