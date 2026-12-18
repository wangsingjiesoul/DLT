package com.fluxword;
import com.fluxword.service.ChoiceService;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;
class ChoiceLabelTest {
    @Test void retainsPartOfSpeechInDisplayedOption() {
        assertThat(ChoiceService.label("adv. 在国外；到国外")).isEqualTo("adv. 在国外");
        assertThat(ChoiceService.label("；adj. 清醒的")).isEqualTo("adj. 清醒的");
    }
    @Test void rejectsEmptyDefinitionsAndBoundsLength() {
        assertThat(ChoiceService.label("n.；；")).isEmpty();
        assertThat(ChoiceService.label("n. "+"词".repeat(120))).hasSize(100);
    }
}
